"""Testes de `dominios/funil/recordes.py` — recordes de dia e mês do ranking SDR/Seller."""
from __future__ import annotations

from app.dominios.funil.recordes import recordes


def test_recorde_do_dia_soma_as_linhas_do_dia_ignora_inativos_e_no_empate_fica_o_mais_antigo():
    ids = [1, 2]
    valores = [
        (1, "2026-10-05", 4),
        (1, "2026-10-05", 3),
        (2, "2026-11-02", 7),
        (2, "2026-11-03", 5),
        (9, "2026-11-04", 50),
        (1, "2026-11-06", None),
    ]

    assert recordes(valores, ids)["dia"] == {"id_user": "1", "valor": 7, "data": "2026-10-05"}
    assert recordes([(1, "2026-10-05", 0)], [1])["dia"] is None
    assert recordes([], [1])["dia"] is None


def test_recorde_do_mes_soma_o_mes_do_calendario_ignora_inativos_e_no_empate_fica_o_mais_antigo():
    ids = [1, 2]
    valores = [
        (1, "2026-10-05", 4),
        (1, "2026-10-20", 6),
        (2, "2026-11-02", 7),
        (2, "2026-11-30", 3),
        (2, "2026-12-01", 9),
        (9, "2026-11-04", 500),
    ]

    assert recordes(valores, ids)["mes"] == {"id_user": "1", "valor": 10, "mes": "2026-10"}
    assert recordes([(1, "2026-10-05", 0)], [1])["mes"] is None
