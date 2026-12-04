"""Recordes do ranking SDR/Seller: melhor dia e melhor mês de uma pessoa ativa em todo o histórico."""
from __future__ import annotations

from datetime import date

INICIO_HISTORICO = date(2020, 1, 1)


def _melhor(somas: dict[tuple[int, str], int]) -> tuple[int, str, int] | None:
    """Maior soma > 0; empate fica com a chave de data (ou mês) mais antiga."""
    if not somas:
        return None
    (id_user, periodo), valor = min(somas.items(), key=lambda kv: (-kv[1], kv[0][1]))
    if valor <= 0:
        return None
    return id_user, periodo, valor


def recordes(valores: list[tuple[int, str, int | None]], ids: list[int]) -> dict:
    """`valores`: (id_user, data "YYYY-MM-DD", valor) de qualquer período; soma por pessoa e dia (e por mês).
    Recorde = maior soma > 0 de uma pessoa de `ids`; empate fica com a data (ou o mês) mais antiga. Sem recorde: None."""
    ativos = set(ids)
    por_dia: dict[tuple[int, str], int] = {}
    por_mes: dict[tuple[int, str], int] = {}
    for id_user, data, valor in valores:
        if id_user not in ativos:
            continue
        chave_dia = (id_user, data)
        por_dia[chave_dia] = por_dia.get(chave_dia, 0) + (valor or 0)
        chave_mes = (id_user, data[:7])
        por_mes[chave_mes] = por_mes.get(chave_mes, 0) + (valor or 0)

    dia = None
    melhor_dia = _melhor(por_dia)
    if melhor_dia:
        id_user, data, valor = melhor_dia
        dia = {"id_user": str(id_user), "valor": valor, "data": data}

    mes = None
    melhor_mes = _melhor(por_mes)
    if melhor_mes:
        id_user, ano_mes, valor = melhor_mes
        mes = {"id_user": str(id_user), "valor": valor, "mes": ano_mes}

    return {"dia": dia, "mes": mes}
