"""Download, cache e funcionamento sem internet, com um espelho local da release."""

import logging
import shutil
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq
import pytest

import brazilcrime as bc
from brazilcrime import _dados

AMOSTRA = Path(_dados._arquivo_amostra("dados.parquet")).parent


def montar_espelho(raiz: Path, versao: str) -> Path:
    """Monta uma release falsa, com dois anos da amostra."""
    pasta = raiz / "download" / versao
    pasta.mkdir(parents=True)
    dados = pq.read_table(AMOSTRA / "dados.parquet")
    linhas = []
    for ano in (2022, 2023):
        arquivo = f"sinesp_vde_{ano}.parquet"
        pq.write_table(dados.filter(pc.equal(dados["ano"], ano)), pasta / arquivo)
        linhas.append((arquivo, ano))
    shutil.copy(AMOSTRA / "pop.parquet", pasta / "sinesp_vde_pop.parquet")
    texto = (AMOSTRA / "meta.json").read_text(encoding="utf-8")
    (pasta / "sinesp_vde_meta.json").write_text(
        texto.replace('"versao": "amostra"', f'"versao": "{versao}"'),
        encoding="utf-8",
    )
    linhas += [("sinesp_vde_pop.parquet", ""), ("sinesp_vde_meta.json", "")]
    csv = ["versao,arquivo,ano,md5"]
    csv += [f"{versao},{a},{ano},{_dados.md5(pasta / a)}" for a, ano in linhas]
    (pasta / "manifesto_parquet.csv").write_text("\n".join(csv) + "\n")
    fixa = raiz / "download" / "dados"
    fixa.mkdir(exist_ok=True)
    shutil.copy(pasta / "manifesto_parquet.csv", fixa / "manifesto_parquet.csv")
    return pasta


@pytest.fixture
def ambiente(tmp_path, monkeypatch):
    espelho = tmp_path / "espelho"
    cache = tmp_path / "cache"
    monkeypatch.setenv("BRAZILCRIME_DADOS_URL", espelho.as_uri())
    monkeypatch.setenv("BRAZILCRIME_CACHE_DIR", str(cache))
    _dados._sessao.clear()
    yield espelho, cache
    _dados._sessao.clear()


def test_baixa_e_guarda_no_cache(ambiente):
    espelho, cache = ambiente
    montar_espelho(espelho, "dados-2026-01-10")
    df = bc.get_sinesp_vde_data(year=2023, typology="Homicídio doloso")
    assert set(df["ano"]) == {2023}
    assert (cache / "dados-2026-01-10" / "sinesp_vde_2023.parquet").exists()
    assert not (cache / "dados-2026-01-10" / "sinesp_vde_2022.parquet").exists()
    assert list(bc.sinesp_vde_cache()["versao"]) == ["dados-2026-01-10"]


def test_versao_datada_e_arquivo_corrompido(ambiente):
    espelho, cache = ambiente
    montar_espelho(espelho, "dados-2026-01-10")
    v = _dados.resolver_versao("dados-2026-01-10")
    local = _dados.arquivo_da_versao(v, "sinesp_vde_2022.parquet")
    esperado = _dados.md5(local)
    local.write_bytes(b"corrompido")
    # o md5 não bate: baixa de novo
    assert _dados.arquivo_da_versao(v, "sinesp_vde_2022.parquet") == local
    assert _dados.md5(local) == esperado


def test_sem_internet_usa_o_cache(ambiente, monkeypatch, caplog):
    espelho, cache = ambiente
    montar_espelho(espelho, "dados-2026-01-10")
    assert bc.get_sinesp_vde_data(year=2022) is not None
    _dados._sessao.clear()
    monkeypatch.setenv("BRAZILCRIME_DADOS_URL", (espelho.parent / "nada").as_uri())
    with caplog.at_level(logging.INFO, logger="brazilcrime"):
        df = bc.get_sinesp_vde_data(year=2022)
    assert df is not None
    assert "using dados-2026-01-10, already downloaded" in caplog.text


def test_sem_internet_e_sem_cache_devolve_none(ambiente, caplog):
    with caplog.at_level(logging.INFO, logger="brazilcrime"):
        assert bc.get_sinesp_vde_data() is None
        assert bc.sinesp_vde_info("dados-2026-01-10") is None
    assert 'data_version="amostra"' in caplog.text


def test_falha_em_um_ano_devolve_none(ambiente, caplog):
    espelho, cache = ambiente
    pasta = montar_espelho(espelho, "dados-2026-01-10")
    (pasta / "sinesp_vde_2023.parquet").unlink()
    with caplog.at_level(logging.INFO, logger="brazilcrime"):
        assert bc.get_sinesp_vde_data() is None
    assert "data of 2023" in caplog.text


def test_mantem_so_tres_versoes(ambiente):
    espelho, cache = ambiente
    montar_espelho(espelho, "dados-2026-01-10")
    for versao in ("dados-2025-10-10", "dados-2025-11-10", "dados-2025-12-10"):
        (cache / versao).mkdir(parents=True)
        (cache / versao / "manifesto_parquet.csv").write_text("x")
    bc.sinesp_vde_info()
    assert list(bc.sinesp_vde_cache()["versao"]) == [
        "dados-2026-01-10",
        "dados-2025-12-10",
        "dados-2025-11-10",
    ]
    bc.sinesp_vde_cache(clear=True)
    assert len(bc.sinesp_vde_cache()) == 0
