"""Compara os resultados com os do pacote R (tests/referencia).

As referências são geradas por tests/referencia/gerar_referencia.R a partir das
consultas de tests/referencia/consultas.json.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import brazilcrime as bc

PASTA = Path(__file__).parent / "referencia"
CONSULTAS = json.loads((PASTA / "consultas.json").read_text(encoding="utf-8"))


def normalizar(df: pd.DataFrame) -> pd.DataFrame:
    """Números como float, datas e textos como texto, linhas ordenadas."""
    out = pd.DataFrame(index=range(len(df)))
    for col in df.columns:
        x = df[col].reset_index(drop=True)
        if pd.api.types.is_datetime64_any_dtype(x):
            out[col] = [None if pd.isna(v) else v.strftime("%Y-%m-%d") for v in x]
        elif pd.api.types.is_bool_dtype(x):
            out[col] = x.astype(float)
        elif pd.api.types.is_numeric_dtype(x):
            out[col] = pd.to_numeric(x).astype(float)
        else:
            out[col] = [None if pd.isna(v) else str(v) for v in x]
    texto = [c for c in out.columns if not pd.api.types.is_float_dtype(out[c])]
    numeros = [c for c in out.columns if c not in texto]
    ordem = out[texto].fillna("￿")
    for c in numeros:
        ordem[c] = out[c].fillna(np.inf)
    return out.loc[ordem.sort_values(list(ordem.columns)).index].reset_index(drop=True)


def ler_referencia(arquivo: Path) -> pd.DataFrame:
    return pd.read_csv(
        arquivo, keep_default_na=False, na_values=["NA"], dtype_backend="numpy_nullable"
    )


def comparar(py: pd.DataFrame, r: pd.DataFrame):
    assert list(py.columns) == list(r.columns)
    assert len(py) == len(r)
    py, r = normalizar(py), normalizar(r)
    for col in py.columns:
        a, b = py[col], r[col]
        if not (pd.api.types.is_float_dtype(a) and pd.api.types.is_float_dtype(b)):

            def texto(x):
                return [None if v is None or pd.isna(v) else str(v) for v in x]

            assert texto(a) == texto(b), col
        else:
            np.testing.assert_allclose(
                a.to_numpy(), b.to_numpy(), rtol=1e-9, equal_nan=True, err_msg=col
            )


@pytest.mark.parametrize(
    "consulta",
    [
        pytest.param(
            q,
            id=q["nome"],
            marks=[]
            if q["args"].get("data_version") == "amostra"
            else [pytest.mark.online],
        )
        for q in CONSULTAS
    ],
)
def test_igual_ao_r(consulta):
    f = bc.get_sinesp_vde_mvi if consulta["funcao"] == "mvi" else bc.get_sinesp_vde_data
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        df = f(**consulta["args"])
    assert df is not None
    comparar(df, ler_referencia(PASTA / f"{consulta['nome']}.csv.gz"))
    for atributo in ("cobertura", "notas"):
        arquivo = PASTA / f"{consulta['nome']}.{atributo}.csv.gz"
        if arquivo.exists():
            assert atributo in df.attrs
            comparar(df.attrs[atributo], ler_referencia(arquivo))
        else:
            assert atributo not in df.attrs
