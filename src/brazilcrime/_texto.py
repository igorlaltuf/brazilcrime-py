"""Comparação de nomes digitados pelo usuário com a grafia da base."""

from __future__ import annotations

import difflib
import re

_COM = "áàâãäéèêëíìîïóòôõöúùûüçñ"
_SEM = "aaaaaeeeeiiiiooooouuuucn"
_TABELA = str.maketrans(_COM, _SEM)


def normalize_text(x) -> str:
    """Remove acentos e caixa e junta espaços repetidos."""
    x = str(x).lower().translate(_TABELA)
    return re.sub(r"\s+", " ", x.strip())


def como_lista(x) -> list:
    """Aceita um valor ou uma sequência (lista, tupla, range, Series...)."""
    if isinstance(x, (str, bytes, int, float)):
        return [x]
    return list(x)


def match_values(x, validos, arg: str) -> list[str]:
    """Converte os valores digitados para a grafia da base.

    Ignora acentos e caixa. Valores inexistentes geram erro, com sugestão
    quando há nome parecido.
    """
    x = como_lista(x)
    validos = list(validos)
    normalizados = {}
    for v in validos:
        normalizados.setdefault(normalize_text(v), v)
    saida, ruins = [], []
    for valor in x:
        achado = normalizados.get(normalize_text(valor))
        if achado is None:
            ruins.append(valor)
        else:
            saida.append(achado)
    if ruins:
        parecidos = []
        for r in ruins:
            for n in difflib.get_close_matches(
                normalize_text(r), list(normalizados), n=5, cutoff=0.75
            ):
                if normalizados[n] not in parecidos:
                    parecidos.append(normalizados[n])
        if 0 < len(parecidos) <= 5:
            dica = f" Did you mean: {', '.join(parecidos)}?"
        elif len(validos) <= 40:
            dica = f" Valid values: {', '.join(sorted(validos))}."
        else:
            dica = ""
        raise ValueError(
            f"Unknown value in `{arg}`: {', '.join(map(str, ruins))}.{dica}"
        )
    return saida
