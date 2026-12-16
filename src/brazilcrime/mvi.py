"""Mortes violentas intencionais (MVI) e crimes violentos letais (CVLI)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from . import _dados
from .vde import (
    _add_population,
    _escolha,
    _month_start,
    _population_message,
    _todos,
    get_sinesp_vde_data,
)

COMPONENTES = {
    "homicidio_doloso": "Homicídio doloso",
    "feminicidio": "Feminicídio",
    "latrocinio": "Roubo seguido de morte (latrocínio)",
    "lesao_corporal_seguida_de_morte": "Lesão corporal seguida de morte",
    "morte_intervencao_agente": "Morte por intervenção de Agente do Estado",
}


def get_sinesp_vde_mvi(
    state="all",
    city="all",
    year="all",
    level="uf",
    granularity="year",
    pop_source=None,
    data_version="latest",
):
    """Intentional violent deaths (MVI and CVLI).

    Adds up the indicators of the SINESP VDE database that make up intentional
    violent deaths, following the definition of the Brazilian Public Security
    Yearbook (Anuário Brasileiro de Segurança Pública).

    By state (``level="uf"``), the result is the MVI: victims of intentional
    homicide, femicide, robbery followed by death (*latrocínio*), bodily injury
    followed by death and deaths caused by state agents. Deaths caused by state
    agents exist only as state totals, so by municipality
    (``level="municipio"``) the result is the CVLI, the same sum without them.

    Only records of the state police forces (``abrangencia == "Estadual"``) are
    used, as in the Yearbook. State totals include the victims whose
    municipality was not reported.

    A month in which any component has no data (NA, or no row because the
    series had not started) has no total. With ``granularity="year"``, the
    yearly figures add up only the months with a total, counted in
    ``n_meses``; keep ``n_meses == 12`` to compare complete years. The
    components are summed over the same months, so they always add up to
    ``valor``.

    Parameters
    ----------
    state, city, year, pop_source, data_version
        As in :func:`get_sinesp_vde_data`.
    level : {"uf", "municipio"}
        State totals (MVI, default) or municipalities (CVLI). Selecting
        ``city`` implies "municipio".
    granularity : {"year", "month"}
        Default "year".

    Returns
    -------
    pandas.DataFrame or None
        One row per place and year (or month), with the victims of each
        component, the total in ``valor``, the female and male victims in
        ``feminino`` and ``masculino`` and ``indicador`` ("MVI" or "CVLI").
        With ``pop_source``, it also has the population and rates of
        :func:`get_sinesp_vde_data`. ``df.attrs["cobertura"]`` and
        ``df.attrs["notas"]`` list incomplete series and methodological notes
        of the components.

    Examples
    --------
    >>> import brazilcrime as bc
    >>> mvi = bc.get_sinesp_vde_mvi(year=2023, pop_source="datasus",
    ...                             data_version="amostra")
    """
    _escolha(level, ("uf", "municipio"), "level")
    _escolha(granularity, ("year", "month"), "granularity")
    if pop_source is not None:
        _escolha(pop_source, ("datasus", "ibge"), "pop_source")
    if not _todos(city):
        level = "municipio"

    componentes = dict(COMPONENTES)
    if level == "municipio":
        del componentes["morte_intervencao_agente"]
    nomes = list(componentes)

    df = get_sinesp_vde_data(
        state=state,
        city=city,
        year=year,
        typology=list(componentes.values()),
        granularity="month",
        data_version=data_version,
    )
    if df is None:
        return None
    cobertura = df.attrs.get("cobertura")
    notas = df.attrs.get("notas")

    df = df[df["abrangencia"] == "Estadual"]
    if level == "municipio":
        df = df[df["nivel_territorial"] == "municipio"]
        lugar = ["uf", "municipio", "cod_ibge"]
    else:
        lugar = ["uf"]
    df = df.assign(componente=df["evento"].map({v: k for k, v in componentes.items()}))
    medidas = ["valor", "feminino", "masculino"]

    # Soma por lugar, mês e componente (NA quando nenhuma linha tem valor)
    chave_mes = lugar + ["ano", "mes"]
    por_comp = _sum_groups(df, chave_mes + ["componente"], medidas)

    # Uma coluna por componente; componente sem linha no mês fica NA
    out = por_comp[chave_mes].drop_duplicates().reset_index(drop=True)
    total = {m: np.zeros(len(out)) for m in medidas}
    chave_out = pd.MultiIndex.from_frame(out)
    for nome in nomes:
        parte = por_comp[por_comp["componente"] == nome]
        parte = parte.set_index(chave_mes)[medidas].reindex(chave_out)
        out[nome] = parte["valor"].to_numpy()
        for m in medidas:
            total[m] = total[m] + parte[m].to_numpy()
    for m in medidas:
        out[m] = total[m]

    if granularity == "year":
        # Só os meses com total entram na soma anual, inclusive nos componentes
        sem_total = out["valor"].isna()
        out.loc[sem_total, nomes + medidas] = np.nan
        out["n_meses"] = (~sem_total).astype(float)
        out = _sum_groups(out, lugar + ["ano"], nomes + medidas + ["n_meses"])
        out["n_meses"] = out["n_meses"].fillna(0).astype("int64")
    else:
        out["data"] = _month_start(out["ano"], out["mes"])

    out["indicador"] = "MVI" if level == "uf" else "CVLI"
    out["unidade"] = "vítimas"
    tempo = [c for c in ("ano", "mes", "data") if c in out.columns]
    final = ["n_meses"] if "n_meses" in out.columns else []
    out = out[lugar + tempo + ["indicador", "unidade"] + nomes + medidas + final]

    if pop_source is not None:
        out = out.assign(nivel_territorial=level)
        if level == "uf":
            out["cod_ibge"] = pd.array([pd.NA] * len(out), dtype="Int32")
        pop = _dados.ler_pop(_dados.resolver_versao(data_version))
        if pop is None:
            return None
        out = _add_population(out, pop_source, pop)
        out = out.drop(columns=["nivel_territorial"])
        if level == "uf":
            out = out.drop(columns=["cod_ibge"])
        _population_message(out, pop_source, granularity)

    out = out.reset_index(drop=True)
    out.attrs = {}
    if cobertura is not None:
        out.attrs["cobertura"] = cobertura
    if notas is not None:
        out.attrs["notas"] = notas
    if pop_source is not None:
        out.attrs["pop_fonte"] = pop_source
    return out


def _sum_groups(df, grupos, medidas):
    """Soma as colunas `medidas` por grupo. Grupo sem nenhum valor fica NA."""
    if len(df) == 0:
        out = df[grupos].copy()
        for m in medidas:
            out[m] = pd.Series(dtype=float)
        return out
    valores = df[grupos].copy()
    for m in medidas:
        valores[m] = pd.to_numeric(df[m]).astype(float)
    out = valores.groupby(grupos, dropna=False, sort=True).sum(min_count=1)
    return out.reset_index()
