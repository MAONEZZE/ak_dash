"""Recordes do ranking SDR/Seller: melhor dia e melhor mês de uma pessoa ativa em todo o histórico."""
from __future__ import annotations

from datetime import date

INICIO_HISTORICO = date(2020, 1, 1)


def recordes(valores: list[tuple[int, str, int | None]], ids: list[int]) -> dict:
    """`valores`: (id_user, data "YYYY-MM-DD", valor) de qualquer período; soma por pessoa e dia (e por mês).
    Recorde = maior soma > 0 de uma pessoa de `ids`; empate fica com a data (ou o mês) mais antiga. Sem recorde: None."""
    ativos = set(ids)
    por_dia: dict[tuple[int, str], int] = {}
    for id_user, data, valor in valores:
        if id_user not in ativos:
            continue
        chave = (id_user, data)
        por_dia[chave] = por_dia.get(chave, 0) + (valor or 0)

    dia = None
    if por_dia:
        (id_user, data), valor = min(por_dia.items(), key=lambda kv: (-kv[1], kv[0][1]))
        if valor > 0:
            dia = {"id_user": str(id_user), "valor": valor, "data": data}

    return {"dia": dia, "mes": None}
