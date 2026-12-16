"""Gera a amostra embutida no pacote (Acre, todos os anos).

A amostra repete a do pacote R (R/sysdata.rda): as linhas de uma UF, os
metadados com a cobertura dessa UF e a população dessa UF. Deve ser gerada de
novo quando o pacote R atualizar a dele, a partir da mesma versão da base:

    uv run python scripts/gerar_amostra.py dados-2026-12-16

Usa o cache e o endereço das releases do pacote (BRAZILCRIME_DADOS_URL).
"""

import json
import sys
from pathlib import Path

import pyarrow.compute as pc
import pyarrow.parquet as pq

from brazilcrime import _dados

UF = "AC"
DESTINO = Path(__file__).resolve().parent.parent / "src/brazilcrime/_amostra"


def main(versao: str) -> None:
    v = _dados.resolver_versao(versao)
    if v is None:
        sys.exit(f"Versão {versao} indisponível.")
    partes = []
    for ano in v["anos"]:
        t = pq.read_table(_dados.arquivo_da_versao(v, f"sinesp_vde_{ano}.parquet"))
        partes.append(t.filter(pc.equal(t["uf"], UF)))
    import pyarrow as pa

    dados = pa.concat_tables(partes)
    opcoes = {"compression": "zstd", "compression_level": 19}
    pq.write_table(dados, DESTINO / "dados.parquet", **opcoes)

    pop = pq.read_table(_dados.arquivo_da_versao(v, "sinesp_vde_pop.parquet"))
    pq.write_table(
        pop.filter(pc.equal(pop["uf"], UF)), DESTINO / "pop.parquet", **opcoes
    )

    texto = _dados.arquivo_da_versao(v, "sinesp_vde_meta.json").read_text("utf-8")
    meta = json.loads(texto)
    cob = meta["cobertura"]
    manter = [i for i, uf in enumerate(cob["uf"]) if uf == UF]
    meta["cobertura"] = {k: [col[i] for i in manter] for k, col in cob.items()}
    meta["versao"] = "amostra"
    meta["linhas"] = dados.num_rows
    (DESTINO / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    print(f"Amostra de {versao}: {dados.num_rows} linhas ({UF}).")


if __name__ == "__main__":
    main(sys.argv[1])
