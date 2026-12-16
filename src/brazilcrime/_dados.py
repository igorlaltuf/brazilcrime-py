"""Acesso à base completa, publicada em releases do GitHub.

Cada extração da fonte é uma release do repositório do pacote R com a etiqueta
"dados-AAAA-MM-DD". Para o Python, ela traz um arquivo Parquet por ano, a
população (sinesp_vde_pop.parquet), os metadados (sinesp_vde_meta.json) e um
manifesto com o md5 de cada arquivo (manifesto_parquet.csv). A release fixa
"dados" guarda o manifesto da versão mais recente. Os arquivos baixados ficam
no cache do usuário, uma pasta por versão; só as versões mais recentes são
mantidas.

Variáveis de ambiente:
    BRAZILCRIME_CACHE_DIR ..... pasta do cache
    BRAZILCRIME_DADOS_URL ..... endereço das releases (padrão: GitHub)
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import urllib.request
from datetime import date
from importlib import resources
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from platformdirs import user_cache_dir

log = logging.getLogger("brazilcrime")

REPO_DADOS = "GiovanniVargette/BrazilCrime"
VERSOES_NO_CACHE = 3
MANIFESTO = "manifesto_parquet.csv"

# Estado da sessão: versão mais recente e arquivos já lidos
_sessao: dict = {}


def data_url() -> str:
    url = os.environ.get("BRAZILCRIME_DADOS_URL", "")
    if not url:
        url = f"https://github.com/{REPO_DADOS}/releases"
    return url.rstrip("/")


def cache_dir() -> Path:
    pasta = os.environ.get("BRAZILCRIME_CACHE_DIR", "")
    return Path(pasta) if pasta else Path(user_cache_dir("brazilcrime"))


def baixar(url: str, destino: Path) -> bool:
    """Baixa `url` em `destino`. Devolve True ou False, sem exceção."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=destino.parent, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f, urllib.request.urlopen(url, timeout=300) as r:
            shutil.copyfileobj(r, f)
        if os.path.getsize(tmp) == 0:
            return False
        os.replace(tmp, destino)
        return True
    except Exception:
        return False
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def md5(arquivo: Path) -> str:
    h = hashlib.md5()
    with open(arquivo, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def ler_manifesto(arquivo: Path) -> pd.DataFrame | None:
    try:
        m = pd.read_csv(arquivo)
    except Exception:
        return None
    if not {"versao", "arquivo", "md5"} <= set(m.columns):
        return None
    return m


def versoes_em_cache() -> list[str]:
    pasta = cache_dir()
    if not pasta.is_dir():
        return []
    versoes = [
        p.name
        for p in pasta.iterdir()
        if p.is_dir() and p.name.startswith("dados-") and (p / MANIFESTO).exists()
    ]
    return sorted(versoes, reverse=True)


def limpar_versoes_antigas(manter: str) -> None:
    """Apaga as versões mais antigas do cache, mantendo `VERSOES_NO_CACHE`."""
    for versao in versoes_em_cache()[VERSOES_NO_CACHE:]:
        if versao != manter:
            shutil.rmtree(cache_dir() / versao, ignore_errors=True)


def aviso_sem_dados(detalhe: str) -> None:
    log.info(
        "Could not download the SINESP VDE database (%s). Check your internet "
        'connection and try again, or use data_version="amostra" for the sample '
        "bundled with the package (Acre).",
        detalhe,
    )
    return None


ERRO_VERSAO = (
    '`data_version` must be "latest", "amostra" or a version such as '
    '"dados-2026-12-10".'
)


def resolver_versao(data_version: str) -> dict | None:
    """Resolve a versão pedida: "amostra", "latest" ou "dados-AAAA-MM-DD".

    Devolve {"versao", "manifesto", "anos"} ou None, com mensagem, se não houver
    como obter o manifesto.
    """
    if not isinstance(data_version, str):
        raise ValueError(ERRO_VERSAO)
    if data_version == "amostra":
        anos = pq.read_table(_arquivo_amostra("dados.parquet"), columns=["ano"])
        return {
            "versao": "amostra",
            "anos": sorted(pc.unique(anos["ano"]).to_pylist()),
        }

    if data_version == "latest":
        if "latest" in _sessao:
            return _sessao["latest"]
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / MANIFESTO
            m = None
            if baixar(f"{data_url()}/download/dados/{MANIFESTO}", local):
                m = ler_manifesto(local)
            if m is None:
                # Sem internet: usa a versão mais recente já baixada
                em_cache = versoes_em_cache()
                if not em_cache:
                    return aviso_sem_dados("the list of versions is not available")
                log.info(
                    "Could not check for a newer version of the database; using "
                    "%s, already downloaded.",
                    em_cache[0],
                )
                data_version = em_cache[0]
            else:
                data_version = str(m["versao"].iloc[0])
                pasta = cache_dir() / data_version
                pasta.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(local, pasta / MANIFESTO)
                limpar_versoes_antigas(manter=data_version)
        v = resolver_versao(data_version)
        _sessao["latest"] = v
        return v

    if not re.fullmatch(r"dados-\d{4}-\d{2}-\d{2}", data_version):
        raise ValueError(ERRO_VERSAO)
    local = cache_dir() / data_version / MANIFESTO
    if not local.exists():
        url = f"{data_url()}/download/{data_version}/{MANIFESTO}"
        if not baixar(url, local):
            return aviso_sem_dados(
                f"version {data_version} not found or no internet connection"
            )
    m = ler_manifesto(local)
    if m is None:
        local.unlink(missing_ok=True)
        return aviso_sem_dados(f"invalid list of files for {data_version}")
    anos = sorted(int(a) for a in m["ano"].dropna())
    return {"versao": data_version, "manifesto": m, "anos": anos}


def arquivo_da_versao(v: dict, arquivo: str) -> Path | None:
    """Caminho local de um arquivo da versão, baixando-o se preciso."""
    local = cache_dir() / v["versao"] / arquivo
    m = v["manifesto"]
    esperado = m.loc[m["arquivo"] == arquivo, "md5"]
    if len(esperado) != 1:
        return None
    esperado = esperado.iloc[0]
    if local.exists() and md5(local) == esperado:
        return local
    url = f"{data_url()}/download/{v['versao']}/{arquivo}"
    if not baixar(url, local):
        return None
    if md5(local) != esperado:
        local.unlink(missing_ok=True)
        return None
    return local


def _arquivo_amostra(nome: str):
    return resources.files("brazilcrime") / "_amostra" / nome


# Colunas de datas dos metadados
_DATAS_META = ("extraido_em", "periodo_inicio", "periodo_fim")
_DATAS_TABELAS = {
    "cobertura": ("primeiro_mes", "ultimo_mes"),
    "notas": ("inicio", "fim"),
}


def ler_json_meta(texto: str) -> dict:
    """Converte o JSON dos metadados: datas e tabelas."""
    meta = json.loads(texto)
    for chave in _DATAS_META:
        if meta.get(chave) is not None:
            meta[chave] = date.fromisoformat(meta[chave])
    for chave, valor in meta.items():
        if isinstance(valor, dict):
            tabela = pd.DataFrame(valor)
            for col in _DATAS_TABELAS.get(chave, ()):
                tabela[col] = pd.to_datetime(tabela[col])
            meta[chave] = tabela
    if isinstance(meta.get("anos"), int):
        meta["anos"] = [meta["anos"]]
    return meta


def ler_meta(v: dict) -> dict | None:
    """Metadados da versão (sinesp_vde_info()). None, com mensagem, se falhar."""
    chave = (v["versao"], "meta")
    if chave in _sessao:
        return _sessao[chave]
    if v["versao"] == "amostra":
        texto = _arquivo_amostra("meta.json").read_text(encoding="utf-8")
    else:
        local = arquivo_da_versao(v, "sinesp_vde_meta.json")
        if local is None:
            return aviso_sem_dados(f"metadata of {v['versao']}")
        texto = local.read_text(encoding="utf-8")
    meta = ler_json_meta(texto)
    _sessao[chave] = meta
    return meta


def para_pandas(tabela: pa.Table) -> pd.DataFrame:
    """Converte para pandas mantendo os inteiros com NA como inteiros."""
    tipos = {
        pa.int8(): pd.Int8Dtype(),
        pa.int16(): pd.Int16Dtype(),
        pa.int32(): pd.Int32Dtype(),
        pa.int64(): pd.Int64Dtype(),
    }
    return tabela.to_pandas(types_mapper=tipos.get)


def ler_pop(v: dict) -> pd.DataFrame | None:
    """Tabela de população da versão. None, com mensagem, se falhar."""
    chave = (v["versao"], "pop")
    if chave in _sessao:
        return _sessao[chave]
    if v["versao"] == "amostra":
        pop = pq.read_table(_arquivo_amostra("pop.parquet"))
    else:
        local = arquivo_da_versao(v, "sinesp_vde_pop.parquet")
        if local is None:
            return aviso_sem_dados(f"population of {v['versao']}")
        pop = pq.read_table(local)
    pop = para_pandas(pop)
    _sessao[chave] = pop
    return pop


def ler_anos(v: dict, anos: list[int], filtro=None) -> pa.Table | None:
    """Linhas dos anos pedidos, como tabela Arrow. None se algum arquivo falhar.

    `filtro`, se dado, recebe a tabela de cada ano logo depois da leitura e
    devolve as linhas que interessam, para que só elas fiquem na memória (a
    base inteira tem 9 milhões de linhas).
    """
    if v["versao"] == "amostra":
        partes = [pq.read_table(_arquivo_amostra("dados.parquet"))]
        partes[0] = partes[0].filter(pc.is_in(partes[0]["ano"], pa.array(anos)))
    else:
        partes = []
        for ano in anos:
            local = arquivo_da_versao(v, f"sinesp_vde_{ano}.parquet")
            if local is None:
                return aviso_sem_dados(f"data of {ano}, {v['versao']}")
            partes.append(pq.read_table(local))
    if filtro is not None:
        partes = [filtro(p) for p in partes]
    return pa.concat_tables(partes)


def sinesp_vde_cache(clear: bool = False) -> pd.DataFrame:
    """Local copies of the SINESP VDE database.

    The functions of the package download the database the first time it is
    used and keep it in a cache folder of the user, one folder per version.
    Only the three most recent versions are kept. This function lists the
    versions in the cache or deletes them.

    The cache folder can be changed with the environment variable
    ``BRAZILCRIME_CACHE_DIR``.

    Parameters
    ----------
    clear : bool
        If True, deletes all downloaded versions.

    Returns
    -------
    pandas.DataFrame
        The versions in the cache, their size in MB and their folder.
    """
    versoes = versoes_em_cache()
    pastas = [cache_dir() / v for v in versoes]
    mb = [
        round(sum(f.stat().st_size for f in p.iterdir() if f.is_file()) / 2**20, 1)
        for p in pastas
    ]
    out = pd.DataFrame({"versao": versoes, "mb": mb, "pasta": [str(p) for p in pastas]})
    if clear:
        for p in pastas:
            shutil.rmtree(p, ignore_errors=True)
        _sessao.clear()
        log.info("%d version(s) deleted from %s.", len(out), cache_dir())
    return out
