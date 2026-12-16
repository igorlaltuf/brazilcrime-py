import logging

import pandas as pd
import pytest

import brazilcrime as bc

A = {"data_version": "amostra"}


def test_amostra_mensal_tem_colunas_da_base():
    df = bc.get_sinesp_vde_data(state="AC", year=2020, **A)
    assert list(df.columns[:5]) == ["uf", "municipio", "cod_ibge", "ano", "mes"]
    assert {"categoria", "unidade", "valor", "nivel_territorial", "data"} <= set(
        df.columns
    )
    assert (df["data"].dt.day == 1).all()
    assert set(df["ano"]) == {2020}


def test_nomes_ignoram_acentos_e_caixa():
    a = bc.get_sinesp_vde_data(state="ac", typology="HOMICIDIO DOLOSO", year=2021, **A)
    b = bc.get_sinesp_vde_data(state="AC", typology="Homicídio doloso", year=2021, **A)
    pd.testing.assert_frame_equal(a, b)


def test_cidade_por_nome_e_por_codigo():
    a = bc.get_sinesp_vde_data(state="AC", city="rio branco", year=2022, **A)
    b = bc.get_sinesp_vde_data(city=1200401, year=2022, **A)
    assert len(a) > 0
    pd.testing.assert_frame_equal(a, b)


def test_erros_de_argumento():
    with pytest.raises(ValueError, match="select a state first"):
        bc.get_sinesp_vde_data(city="Rio Branco", **A)
    with pytest.raises(ValueError, match="Unknown value in `state`"):
        bc.get_sinesp_vde_data(state="XX", **A)
    with pytest.raises(ValueError, match="Did you mean: Homicídio doloso"):
        bc.get_sinesp_vde_data(typology="Homicidio dolosso", **A)
    with pytest.raises(ValueError, match="`year` must be"):
        bc.get_sinesp_vde_data(year=2010, **A)
    with pytest.raises(ValueError, match="Unknown IBGE municipality code"):
        bc.get_sinesp_vde_data(city=1234567, **A)
    with pytest.raises(ValueError, match="`granularity`"):
        bc.get_sinesp_vde_data(granularity="day", **A)
    with pytest.raises(ValueError, match="`data_version`"):
        bc.get_sinesp_vde_data(data_version="2026-12-16")
    with pytest.raises(ValueError, match="not both"):
        bc.get_sinesp_vde_data(state="AC", city=["Rio Branco", 1200401], **A)


def test_ano_como_texto():
    a = bc.get_sinesp_vde_data(state="AC", year="2023", typology="Feminicídio", **A)
    b = bc.get_sinesp_vde_data(state="AC", year=2023, typology="Feminicídio", **A)
    pd.testing.assert_frame_equal(a, b)


def test_aviso_de_indicador_so_estadual_com_cidade():
    with pytest.warns(UserWarning, match="only available as state totals"):
        df = bc.get_sinesp_vde_data(
            state="AC",
            city="Rio Branco",
            typology=["Homicídio doloso", "Furto de veículo"],
            **A,
        )
    assert set(df["evento"]) == {"Homicídio doloso"}


def test_anual_soma_meses_e_conta_n_meses():
    mes = bc.get_sinesp_vde_data(state="AC", typology="Homicídio doloso", **A)
    ano = bc.get_sinesp_vde_data(
        state="AC", typology="Homicídio doloso", granularity="year", **A
    )
    assert "mes" not in ano.columns and "data" not in ano.columns
    assert ano["valor"].sum() == pytest.approx(mes["valor"].sum())
    assert ano["n_meses"].max() == 12


def test_taxas_e_ano_de_populacao(caplog):
    with caplog.at_level(logging.INFO, logger="brazilcrime"):
        df = bc.get_sinesp_vde_data(
            state="AC",
            typology="Homicídio doloso",
            granularity="year",
            pop_source="ibge",
            **A,
        )
    uf = df[df["nivel_territorial"] == "municipio"]
    assert (uf.loc[uf["ano"] == 2023, "pop_ano"] == 2022).all()
    assert df["taxa_feminina_100mil"].isna().all()
    assert df.attrs["pop_fonte"] == "ibge"
    assert "use the latest earlier year" in caplog.text
    nao_inf = df[df["nivel_territorial"] == "municipio nao informado"]
    assert nao_inf["populacao"].isna().all()


def test_mensagem_da_versao(caplog):
    with caplog.at_level(logging.INFO, logger="brazilcrime"):
        bc.get_sinesp_vde_data(state="AC", year=2024, **A)
    assert 'version "amostra"' in caplog.text


def test_mvi_componentes_somam_o_total():
    df = bc.get_sinesp_vde_mvi(**A)
    comp = df[
        [
            "homicidio_doloso",
            "feminicidio",
            "latrocinio",
            "lesao_corporal_seguida_de_morte",
            "morte_intervencao_agente",
        ]
    ].sum(axis=1)
    assert comp.to_numpy() == pytest.approx(df["valor"].to_numpy())
    assert (df["indicador"] == "MVI").all()


def test_cvli_por_cidade():
    df = bc.get_sinesp_vde_mvi(state="AC", city="Rio Branco", **A)
    assert (df["indicador"] == "CVLI").all()
    assert "morte_intervencao_agente" not in df.columns
    assert set(df["cod_ibge"]) == {1200401}


def test_info_pop_dicionario_notas():
    info = bc.sinesp_vde_info("amostra")
    assert info["versao"] == "amostra"
    assert set(info["cobertura"]["uf"]) == {"AC"}
    assert str(info["periodo_inicio"]) == "2015-01-01"
    pop = bc.sinesp_vde_pop("amostra")
    assert set(pop["fonte"]) == {"datasus", "ibge"}
    assert set(pop["uf"]) == {"AC"}
    dic = bc.sinesp_vde_dicionario()
    assert {"evento", "categoria", "unidade", "coluna_contagem"} <= set(dic.columns)
    notas = bc.sinesp_vde_notas()
    assert pd.api.types.is_datetime64_any_dtype(notas["inicio"])
