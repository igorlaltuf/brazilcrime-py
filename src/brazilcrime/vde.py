"""Dados do Sinesp VDE: consulta, metadados e população."""

from __future__ import annotations

import logging
import math
import numbers
import warnings

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

from . import _dados
from ._texto import como_lista, match_values

log = logging.getLogger("brazilcrime")

# Colunas de contagem da base do Sinesp VDE
COUNT_COLS = [
    "feminino",
    "masculino",
    "nao_informado",
    "total",
    "total_peso",
    "total_vitima",
    "valor",
]

NAO_INFORMADO = "NÃO INFORMADO"


def _todos(x) -> bool:
    return isinstance(x, str) and x == "all"


def _escolha(valor, opcoes, arg):
    if valor not in opcoes:
        raise ValueError(f"`{arg}` must be one of: {', '.join(map(repr, opcoes))}.")
    return valor


def _anos(year, disponiveis):
    """Valida `year`: "all", um ano ou vários (aceita anos escritos como texto)."""
    if _todos(year):
        return "all"
    anos = []
    for a in como_lista(year):
        try:
            f = float(a)
        except (TypeError, ValueError):
            f = math.nan
        anos.append(f)
    if not anos or not all(f in disponiveis for f in anos):
        raise ValueError(
            f'`year` must be "all" or years between {min(disponiveis)} and '
            f"{max(disponiveis)}."
        )
    return [int(f) for f in anos]


def _codigos(city) -> bool:
    """True se `city` traz códigos do IBGE; False se traz nomes."""
    valores = como_lista(city)
    if all(isinstance(c, str) for c in valores):
        return False
    if all(isinstance(c, numbers.Number) and not isinstance(c, bool) for c in valores):
        return True
    raise ValueError(
        "`city` must be municipality names (text) or IBGE codes (numbers), not both."
    )


def get_sinesp_vde_data(
    state="all",
    city="all",
    year="all",
    category="all",
    typology="all",
    granularity="month",
    pop_source=None,
    data_version="latest",
):
    """Public security data from SINESP VDE.

    Returns data from the SINESP VDE database of the Brazilian Ministry of
    Justice and Public Security, by state and, for part of the indicators, by
    municipality. It supports filtering by state, city, year, crime category
    and typology. It works like ``get_sinesp_vde_data()`` of the R package
    BrazilCrime and reads the same dated copies of the database.

    The function does not query the Ministry's website: it reads a dated copy
    of the database, extracted every month and published as a release of the
    BrazilCrime repository on GitHub. The copy is downloaded the first time it
    is used (only the years requested) and kept in a cache folder (see
    :func:`sinesp_vde_cache`). Use :func:`sinesp_vde_info` to see when the copy
    was extracted and which period it covers.

    **Reproducibility.** ``data_version="latest"`` uses the most recent copy.
    To get the same results later, record the version reported in the message
    (or by :func:`sinesp_vde_info`) and pass it in ``data_version``, e.g.
    ``data_version="dados-2026-12-16"``: every copy stays available.

    Without internet access, the function uses the most recent copy already
    downloaded; if there is none, it returns None with a message.
    ``data_version="amostra"`` uses a small sample bundled with the package
    (the state of Acre, all years), which works offline.

    Parameters
    ----------
    state : str or list of str
        State abbreviation(s), e.g. "SP". Default "all".
    city : str, int or list
        Municipality names (require ``state``) or 7-digit IBGE codes.
        Default "all".
    year : int or list of int
        Year(s). Default "all".
    category : str or list of str
        Crime category (column ``categoria`` of :func:`sinesp_vde_dicionario`).
    typology : str or list of str
        Indicator, e.g. "Furto de veículo" (column ``evento`` of
        :func:`sinesp_vde_dicionario`).
    granularity : {"month", "year"}
        With "year", counts are summed within each year and the columns ``mes``
        and ``data`` are replaced by ``n_meses``, the number of months with
        data in that year (below 12 means the year is incomplete).
    pop_source : {None, "datasus", "ibge"}
        Population used to compute rates per 100,000 inhabitants (see
        :func:`sinesp_vde_pop`). Default None, no rates.
    data_version : str
        "latest" (default), a version such as "dados-2026-12-16", or "amostra".

    Returns
    -------
    pandas.DataFrame or None
        None if the database cannot be obtained. Otherwise, one row per place,
        indicator, breakdown and month (or year). Besides the columns of the
        source, it has ``cod_ibge``, ``categoria``, ``unidade``, ``valor`` (the
        count that applies to the indicator of the row, in ``unidade``) and
        ``nivel_territorial`` ("municipio", "uf" or "municipio nao informado").
        With ``pop_source``, it also has ``pop_ano``, ``populacao``,
        ``taxa_100mil``, ``populacao_feminina``, ``populacao_masculina``,
        ``taxa_feminina_100mil`` and ``taxa_masculina_100mil``.

        ``df.attrs["cobertura"]`` lists the series (state x indicator x
        ``abrangencia``) that do not cover the whole period requested and
        ``df.attrs["notas"]`` the methodological notes of the states that apply
        to the result, when there are any.

    Notes
    -----
    The rules (counting unit, territorial level, coverage, breakdowns,
    population and rates) are the same as in the R package; see the help page
    of ``get_sinesp_vde_data()`` there or the README of this package.

    Names given in ``state``, ``city``, ``category`` and ``typology`` are
    matched ignoring case and accents. A value that does not exist in the
    database is an error, so that a typo does not silently return an empty
    result.

    Examples
    --------
    >>> import brazilcrime as bc
    >>> ac = bc.get_sinesp_vde_data(state="AC", year=2022, granularity="year",
    ...                             data_version="amostra")
    """
    _escolha(granularity, ("month", "year"), "granularity")
    if pop_source is not None:
        _escolha(pop_source, ("datasus", "ibge"), "pop_source")

    filtra_cidade = not _todos(city) and city is not False
    por_codigo = _codigos(city) if filtra_cidade else False
    if filtra_cidade and not por_codigo and _todos(state):
        raise ValueError("To select a city, it is necessary to select a state first.")

    v = _dados.resolver_versao(data_version)
    if v is None:
        return None
    year = _anos(year, v["anos"])
    anos_ler = v["anos"] if _todos(year) else sorted(set(year))
    meta = _dados.ler_meta(v)
    if meta is None:
        return None
    dic = meta["dicionario"]
    cob = meta["cobertura"]

    # Valida os nomes antes de baixar os anos pedidos
    if not _todos(state):
        state = match_values(state, sorted(cob["uf"].unique()), "state")
    eventos = list(dic["evento"])
    if not _todos(category):
        category = match_values(category, dic["categoria"].unique(), "category")
        eventos = list(dic.loc[dic["categoria"].isin(category), "evento"])
    if not _todos(typology):
        typology = match_values(typology, dic["evento"], "typology")
        eventos = [e for e in eventos if e in typology]

    # Filtra UF e indicadores ano a ano, ao ler cada arquivo, guardando antes de
    # filtrar os indicadores os municípios válidos para `city`.
    municipios: set = set()
    codigos: set = set()
    valores_eventos = pa.array(eventos, type=pa.string())

    def filtrar_ano(t: pa.Table) -> pa.Table:
        if not _todos(state):
            t = t.filter(pc.is_in(t["uf"], pa.array(state, type=pa.string())))
        if filtra_cidade:
            municipios.update(pc.unique(t["municipio"]).to_pylist())
            codigos.update(pc.unique(t["cod_ibge"]).drop_null().to_pylist())
        return t.filter(pc.is_in(t["evento"], valores_eventos))

    tabela = _dados.ler_anos(v, anos_ler, filtrar_ano)
    if tabela is None:
        return None
    df = _dados.para_pandas(tabela)

    # A categoria vem do dicionário de indicadores, que cobre todos os eventos
    categoria = df["evento"].map(
        dict(zip(dic["evento"], dic["categoria"], strict=True))
    )
    df.insert(df.columns.get_loc("evento"), "categoria", categoria)

    # Séries (UF x indicador x abrangência) pedidas, tiradas da tabela de
    # cobertura, para avaliar a cobertura mesmo quando o período pedido não tem
    # nenhuma linha de alguma delas.
    series = cob.loc[cob["evento"].isin(eventos), ["uf", "evento", "abrangencia"]]
    if not _todos(state):
        series = series[series["uf"].isin(state)]

    if filtra_cidade:
        # Indicadores sem desagregação municipal somem ao filtrar por município:
        # avisa quando o usuário pediu explicitamente algum deles em `typology`.
        if not _todos(typology):
            so_estado = set(dic.loc[dic["nivel_territorial"] == "uf", "evento"])
            so_uf = [e for e in df["evento"].unique() if e in so_estado]
            if so_uf:
                warnings.warn(
                    "These indicators are only available as state totals and were "
                    f"dropped by the `city` filter: {', '.join(so_uf)}. See "
                    "`sinesp_vde_dicionario()`.",
                    stacklevel=2,
                )
        if por_codigo:
            pedidos = [int(c) for c in como_lista(city)]
            desconhecidos = [c for c in pedidos if c not in codigos]
            if desconhecidos:
                raise ValueError(
                    "Unknown IBGE municipality code in `city`: "
                    f"{', '.join(map(str, desconhecidos))}."
                )
            df = df[df["cod_ibge"].isin(pedidos)]
        else:
            nomes = match_values(city, sorted(municipios - {NAO_INFORMADO}), "city")
            df = df[df["municipio"].isin(nomes)]
        df = df.reset_index(drop=True)

    df = _add_dictionary_columns(df, dic)

    if granularity == "year":
        df = _summarise_by_year(df)
    else:
        # Coluna 'data': primeiro dia do mês de referência
        df["data"] = _month_start(df["ano"], df["mes"])

    if pop_source is not None:
        pop = _dados.ler_pop(v)
        if pop is None:
            return None
        df = _add_population(df, pop_source, pop)

    incompletas = _incomplete_series(df, series, year, meta)
    if len(incompletas) > 0:
        df.attrs["cobertura"] = incompletas
    notas = _applicable_notes(df, series, year, meta["notas"])
    if len(notas) > 0:
        df.attrs["notas"] = notas

    log.info(
        'SINESP VDE data, version "%s" (extracted on %s, covering %s to %s).',
        meta["versao"],
        meta["extraido_em"].isoformat(),
        meta["periodo_inicio"].strftime("%Y-%m"),
        meta["periodo_fim"].strftime("%Y-%m"),
    )
    if len(incompletas) > 0:
        log.info(
            "%d series (state x indicator) in this result do not cover the whole "
            'period requested. See df.attrs["cobertura"] and sinesp_vde_info().',
            len(incompletas),
        )
    if len(notas) > 0:
        log.info(
            "%d methodological notes from the states apply to this result. See "
            'df.attrs["notas"] and sinesp_vde_notas().',
            len(notas),
        )
        indisp = notas[notas["tipo"] == "indisponivel"]
        zeros = list(dict.fromkeys(indisp["uf"] + " " + indisp["evento"]))
        if zeros:
            mais = f" and {len(zeros) - 5} more" if len(zeros) > 5 else ""
            log.info(
                "Some series include periods the state reports as unavailable. "
                "Zeros recorded by the source in them are shown as NA: %s%s.",
                ", ".join(zeros[:5]),
                mais,
            )
    if pop_source is not None:
        _population_message(df, pop_source, granularity)
    return df


def _population_message(df, pop_source, granularity):
    """Mensagem sobre a fonte de população e os anos substituídos."""
    trocados = df.loc[
        df["pop_ano"].notna() & (df["pop_ano"] != df["ano"]), "ano"
    ].unique()
    partes = [
        "Rates per 100,000 inhabitants use population from "
        + {"datasus": "DataSUS/Ripsa", "ibge": "IBGE"}[pop_source]
        + "."
    ]
    if len(trocados) > 0:
        anos = ", ".join(str(a) for a in sorted(int(a) for a in trocados))
        partes.append(
            f" Years without a population figure ({anos}) use the latest earlier "
            "year (see `pop_ano`)."
        )
    if granularity == "month":
        partes.append(" Monthly rates are not annualized.")
    if pop_source == "ibge":
        partes.append(" IBGE has no population by sex: rates by sex are NA.")
    partes.append(" See sinesp_vde_pop().")
    log.info("".join(partes))


def sinesp_vde_info(data_version="latest"):
    """Information about a copy of the SINESP VDE database.

    Reports when a copy was extracted from the Ministry of Justice and Public
    Security, which period it covers and how complete each series is.

    Parameters
    ----------
    data_version : str
        "latest" (default), a version such as "dados-2026-12-16" or "amostra".

    Returns
    -------
    dict or None
        None if the information cannot be downloaded. Otherwise, a dict with
        ``versao`` (to be passed in ``data_version``), ``extraido_em``,
        ``fonte``, ``periodo_inicio``, ``periodo_fim``, ``anos``, ``linhas``,
        ``linhas_fonte`` and the data frames ``arquivos`` (source spreadsheets),
        ``cobertura`` (first and last month with data and number of months with
        and without data of each state x indicator x ``abrangencia``),
        ``dicionario``, ``notas`` and ``populacao`` (years of population of
        each source).
    """
    v = _dados.resolver_versao(data_version)
    if v is None:
        return None
    return _dados.ler_meta(v)


def sinesp_vde_pop(data_version="latest"):
    """Population of municipalities and states.

    Resident population by year, used by :func:`get_sinesp_vde_data` and
    :func:`get_sinesp_vde_mvi` to compute rates per 100,000 inhabitants. It can
    also be joined to the data by ``cod_ibge`` (municipalities) or ``uf``
    (states). The table is part of each dated copy of the database.

    Two sources are available, and they differ mainly around the 2022 Census:

    - ``"datasus"``: municipal estimates revised by the Ministry of Health
      (Ripsa method) after the 2022 Census, consistent with the IBGE
      projections, so the series has no break in 2022. Has population by sex.
    - ``"ibge"``: official IBGE estimates and, for 2022, the Census count. The
      series drops between 2021 and 2022, and IBGE published no estimate for
      2023.

    Years missing from a source are not filled in this table:
    :func:`get_sinesp_vde_data` uses the latest earlier year and reports it in
    ``pop_ano``.

    Parameters
    ----------
    data_version : str
        "latest" (default), a version such as "dados-2026-12-16" or "amostra".

    Returns
    -------
    pandas.DataFrame or None
        Columns ``fonte``, ``nivel``, ``uf``, ``cod_ibge``, ``ano``,
        ``populacao``, ``populacao_masculina`` and ``populacao_feminina``.
    """
    v = _dados.resolver_versao(data_version)
    if v is None:
        return None
    return _dados.ler_pop(v).copy()


def sinesp_vde_dicionario() -> pd.DataFrame:
    """Dictionary of the SINESP VDE indicators.

    One row per indicator (``evento``): ``categoria``, counting unit
    (``unidade``), column of the source that holds the count
    (``coluna_contagem``), territorial level (``nivel_territorial``: "municipio"
    or "uf") and additional breakdowns (``desagregacoes``). Bundled with the
    package; :func:`sinesp_vde_info` gives the dictionary of each version.
    """
    return _dados.ler_meta(_dados.resolver_versao("amostra"))["dicionario"].copy()


def sinesp_vde_notas() -> pd.DataFrame:
    """Methodological notes of the states.

    Summary, by state and indicator, of the methodological notes that state
    managers send to the Ministry: ``uf``, ``evento``, ``inicio`` and ``fim``
    (NaT if the note applies from the beginning or up to the end of the
    series), ``tipo`` ("indisponivel", "cobertura parcial", "definicao", "data
    de contagem" or "valor atipico") and ``nota`` (in Portuguese). Bundled with
    the package; :func:`sinesp_vde_info` gives the notes of each version.
    """
    return _dados.ler_meta(_dados.resolver_versao("amostra"))["notas"].copy()


def _incomplete_series(df, series, year, meta):
    """Séries da consulta que não cobrem todo o período pedido."""
    inicio = pd.Timestamp(meta["periodo_inicio"])
    fim = pd.Timestamp(meta["periodo_fim"])
    if not _todos(year):
        inicio = max(inicio, pd.Timestamp(min(year), 1, 1))
        fim = min(fim, pd.Timestamp(max(year), 12, 1))

    # com filtro de município, só interessam os indicadores que restaram
    if len(df) > 0:
        series = series[series["evento"].isin(df["evento"].unique())]

    cob = meta["cobertura"].merge(
        series.drop_duplicates(), on=["uf", "evento", "abrangencia"]
    )
    incompleta = (
        cob["primeiro_mes"].isna()
        | (cob["primeiro_mes"] > inicio)
        | (cob["ultimo_mes"] < fim)
    )
    cob = cob[incompleta]
    return cob.sort_values(["uf", "evento", "abrangencia"]).reset_index(drop=True)


def _applicable_notes(df, series, year, notas):
    """Notas metodológicas das UFs que valem para as séries e anos da consulta.

    As notas são dos gestores estaduais: não valem para as polícias federais.
    """
    series = series[series["abrangencia"] == "Estadual"]
    if len(df) > 0:
        series = series[series["evento"].isin(df["evento"].unique())]
    pares = set(zip(series["uf"], series["evento"], strict=True))
    notas = notas[[p in pares for p in zip(notas["uf"], notas["evento"], strict=True)]]
    if not _todos(year):
        ano_inicio = notas["inicio"].dt.year.fillna(-np.inf).to_numpy()
        ano_fim = notas["fim"].dt.year.fillna(np.inf).to_numpy()
        anos = np.array(year, dtype=float)
        vale = [
            bool(np.any((anos >= i) & (anos <= f)))
            for i, f in zip(ano_inicio, ano_fim, strict=True)
        ]
        notas = notas[vale]
    return notas.reset_index(drop=True)


def _add_population(df, fonte, pop):
    """Acrescenta população e taxa por 100 mil habitantes.

    Linhas municipais usam a população do município; as demais (UF e polícias
    federais), a da UF; linhas de município não informado ficam sem população.
    Anos sem população na fonte usam o ano anterior mais recente, registrado em
    `pop_ano`.
    """
    pop = pop[pop["fonte"] == fonte]
    chave_pop = np.where(
        pop["nivel"] == "municipio",
        "m" + pop["cod_ibge"].astype("string").fillna(""),
        "u" + pop["uf"].astype("string"),
    )
    municipal = (df["nivel_territorial"] == "municipio").to_numpy()
    chave_df = pd.Series(
        np.where(
            municipal,
            "m" + df["cod_ibge"].astype("string").fillna(""),
            "u" + df["uf"].astype("string"),
        ),
        index=df.index,
        dtype=object,
    )
    chave_df[(df["nivel_territorial"] == "municipio nao informado").to_numpy()] = None

    # Para cada ano da consulta, o ano de população usado em cada lugar: o mesmo
    # ano ou, se faltar, o anterior mais recente.
    pop_anos = pop["ano"].to_numpy(dtype=int)
    pop_ano = pd.Series(pd.NA, index=df.index, dtype="Int64")
    for a in pd.unique(df["ano"]):
        disponivel = pop_anos <= int(a)
        ultimo = (
            pd.Series(pop_anos[disponivel], index=chave_pop[disponivel])
            .groupby(level=0)
            .max()
        )
        linhas = (df["ano"] == a).to_numpy()
        pop_ano[linhas] = chave_df[linhas].map(ultimo).astype("Int64")

    indice = pd.MultiIndex.from_arrays([chave_pop, pop_anos])
    tabela = pop.set_axis(indice)[
        ["populacao", "populacao_feminina", "populacao_masculina"]
    ]
    busca = pd.MultiIndex.from_arrays([chave_df.to_numpy(), pop_ano.to_numpy()])
    achados = tabela.reindex(busca)

    def numero(x):
        return pd.to_numeric(pd.Series(np.asarray(x, dtype=object))).astype(float)

    df = df.copy()
    df["pop_ano"] = pop_ano
    df["populacao"] = achados["populacao"].to_numpy()
    df["taxa_100mil"] = (
        numero(df["valor"]).to_numpy() / numero(df["populacao"]).to_numpy() * 1e5
    )
    # Taxas por sexo: só a fonte "datasus" traz população por sexo, e só os
    # indicadores de vítimas têm as colunas feminino e masculino.
    df["populacao_feminina"] = achados["populacao_feminina"].to_numpy()
    df["populacao_masculina"] = achados["populacao_masculina"].to_numpy()
    df["taxa_feminina_100mil"] = (
        numero(df["feminino"]).to_numpy()
        / numero(df["populacao_feminina"]).to_numpy()
        * 1e5
    )
    df["taxa_masculina_100mil"] = (
        numero(df["masculino"]).to_numpy()
        / numero(df["populacao_masculina"]).to_numpy()
        * 1e5
    )
    df.attrs["pop_fonte"] = fonte
    return df


def _add_dictionary_columns(df, dic):
    """Acrescenta unidade, valor e nível territorial da linha."""
    i = dic.set_index("evento")
    coluna = df["evento"].map(i["coluna_contagem"]).to_numpy()

    valor = df["total"].astype("float64").to_numpy(na_value=np.nan).copy()
    vitima = coluna == "total_vitima"
    peso = coluna == "total_peso"
    valor[vitima] = (
        df["total_vitima"].astype("float64").to_numpy(na_value=np.nan)[vitima]
    )
    valor[peso] = df["total_peso"].astype("float64").to_numpy(na_value=np.nan)[peso]

    nivel = df["evento"].map(i["nivel_territorial"]).to_numpy(dtype=object)
    nivel[(nivel == "municipio") & df["cod_ibge"].isna().to_numpy()] = (
        "municipio nao informado"
    )

    df = df.copy()
    df["unidade"] = df["evento"].map(i["unidade"]).to_numpy()
    df["valor"] = valor
    df["nivel_territorial"] = nivel
    return df


def _summarise_by_year(df):
    """Agrega os dados mensais por ano, mantendo as demais dimensões.

    Colunas sem nenhum valor no grupo continuam NA (em vez de virar zero), para
    não transformar "indicador sem essa contagem" em zero.
    """
    contagens = [c for c in COUNT_COLS if c in df.columns]
    grupos = [c for c in df.columns if c not in contagens and c not in ("mes", "data")]
    if len(df) == 0:
        out = df[grupos + contagens].copy()
        out["n_meses"] = pd.Series(dtype="int64")
        return out
    agrupado = df.groupby(grupos, dropna=False, sort=True, observed=True)
    out = agrupado[contagens].sum(min_count=1)
    out["n_meses"] = agrupado["mes"].nunique().astype("int64")
    return out.reset_index()


def _month_start(ano, mes):
    """Primeiro dia do mês, como datetime64."""
    return pd.to_datetime(
        pd.DataFrame({"year": ano.astype(int), "month": mes.astype(int), "day": 1})
    )
