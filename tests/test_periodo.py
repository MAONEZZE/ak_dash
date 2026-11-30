from __future__ import annotations

from datetime import date, datetime, time

import pytest

from app.periodo import TZ_SP, dias_uteis_decorridos, dias_uteis_meta, horas_restantes, resolver_periodo, semana_iso


def test_resolver_periodo_dia():
    p = resolver_periodo("dia", "2026-04-15")
    assert p.inicio == p.fim == date(2026, 4, 15)


def test_resolver_periodo_mes():
    p = resolver_periodo("mes", "2026-04")
    assert p.inicio == date(2026, 4, 1)
    assert p.fim == date(2026, 4, 30)


def test_resolver_periodo_ano():
    p = resolver_periodo("ano", "2026")
    assert p.inicio == date(2026, 1, 1)
    assert p.fim == date(2026, 12, 31)


def test_resolver_periodo_invalido_levanta_value_error():
    with pytest.raises(ValueError):
        resolver_periodo("mes", "2026-04-15")  # granularidade mes mas formato de dia
    with pytest.raises(ValueError):
        resolver_periodo("semana", "2026-04")  # granularidade inexistente


def test_dias_uteis_decorridos_sem_contar_futuro():
    # Abril/2026: dia 1 é quarta-feira. Pedindo o mês inteiro mas com "hoje"
    # no dia 3 (sexta), só conta seg/qua/qui/sex = 3 dias úteis decorridos.
    dias = dias_uteis_decorridos(date(2026, 4, 1), date(2026, 4, 30), hoje=date(2026, 4, 3))
    assert dias == 3


def test_dias_uteis_decorridos_mes_inteiro_ja_passado():
    # Abril/2026 completo: 22 dias úteis.
    dias = dias_uteis_decorridos(date(2026, 4, 1), date(2026, 4, 30), hoje=date(2026, 4, 30))
    assert dias == 22


def test_dias_uteis_decorridos_periodo_futuro_e_zero():
    dias = dias_uteis_decorridos(date(2026, 5, 1), date(2026, 5, 31), hoje=date(2026, 4, 3))
    assert dias == 0


# --- granularidade "semana" (segunda a domingo, ISO)


def test_semana_iso_vai_de_segunda_a_domingo():
    p = resolver_periodo("semana", "2026-W38")
    assert (p.granularidade, p.inicio, p.fim) == ("semana", date(2026, 9, 14), date(2026, 9, 20))
    assert p.inicio.weekday() == 0 and p.fim.weekday() == 6


def test_semana_iso_do_dia_e_a_semana_que_contem_o_dia():
    assert semana_iso(date(2026, 9, 15)) == "2026-W38"
    p = resolver_periodo("semana", semana_iso(date(2026, 9, 15)))
    assert p.inicio <= date(2026, 9, 15) <= p.fim


def test_semana_virada_de_ano_usa_calendario_iso_nao_o_civil():
    # 31/12/2025 cai na semana 1 de 2026 pelo ISO — o rótulo tem que dizer 2026.
    assert semana_iso(date(2025, 12, 31)) == "2026-W01"


def test_semana_com_formato_invalido_levanta_valueerror():
    for valor in ("2026-38", "2026-W99", "abc", ""):
        with pytest.raises(ValueError):
            resolver_periodo("semana", valor)


def test_semana_tem_5_dias_uteis():
    p = resolver_periodo("semana", "2026-W38")
    assert dias_uteis_decorridos(p.inicio, p.fim, hoje=p.fim) == 5


def test_resolver_periodo_custom():
    p = resolver_periodo("custom", "2026-09-28..2026-10-02")
    assert (p.granularidade, p.inicio, p.fim) == ("custom", date(2026, 9, 28), date(2026, 10, 2))


def test_resolver_periodo_custom_de_um_dia_so():
    p = resolver_periodo("custom", "2026-10-02..2026-10-02")
    assert p.inicio == p.fim == date(2026, 10, 2)


@pytest.mark.parametrize("valor", ["2026-10-02", "2026-10-05..2026-10-01", "x..y"])
def test_resolver_periodo_custom_invalido(valor):
    with pytest.raises(ValueError):
        resolver_periodo("custom", valor)


def test_dias_uteis_totais_mes_inteiro_usa_dias_mes_e_ano_inteiro_12_vezes(monkeypatch):
    import dataclasses

    from app import periodo

    monkeypatch.setattr(periodo, "settings", dataclasses.replace(periodo.settings, dias_mes=20))
    assert periodo.dias_uteis_totais(date(2026, 2, 1), date(2026, 2, 28)) == 20
    assert periodo.dias_uteis_totais(date(2026, 12, 1), date(2026, 12, 31)) == 20
    assert periodo.dias_uteis_totais(date(2026, 1, 1), date(2026, 12, 31)) == 240
    assert periodo.dias_uteis_totais(date(2026, 9, 14), date(2026, 9, 20)) == 5

    monkeypatch.setattr(periodo, "settings", dataclasses.replace(periodo.settings, dias_mes=21))
    assert periodo.dias_uteis_totais(date(2026, 12, 1), date(2026, 12, 31)) == 21


def test_eh_mes_inteiro_so_do_dia_1_ao_ultimo_dia_do_mesmo_mes():
    from app import periodo

    casos = [
        ((date(2026, 11, 1), date(2026, 11, 30)), True),
        ((date(2026, 2, 1), date(2026, 2, 28)), True),
        ((date(2026, 11, 1), date(2026, 11, 29)), False),
        ((date(2026, 11, 2), date(2026, 11, 30)), False),
        ((date(2026, 11, 1), date(2026, 12, 31)), False),
        ((date(2026, 1, 1), date(2026, 12, 31)), False),
    ]
    assert [periodo.eh_mes_inteiro(inicio, fim) for (inicio, fim), _ in casos] == [esperado for _, esperado in casos]


def test_dias_uteis_meta_limita_decorridos_ao_total():
    dez_inicio, dez_fim = date(2026, 12, 1), date(2026, 12, 31)
    assert dias_uteis_meta(dez_inicio, dez_fim, date(2026, 12, 31)) == {"decorridos": 20, "total": 20}
    assert dias_uteis_meta(dez_inicio, dez_fim, date(2026, 12, 15)) == {"decorridos": 11, "total": 20}

    fev_inicio, fev_fim = date(2026, 2, 1), date(2026, 2, 28)
    assert dias_uteis_meta(fev_inicio, fev_fim, date(2026, 2, 27)) == {"decorridos": 20, "total": 20}
    assert dias_uteis_meta(fev_inicio, fev_fim, date(2026, 1, 10)) == {"decorridos": 0, "total": 20}


@pytest.mark.parametrize(
    "dia, hora, esperado",
    [
        (date(2026, 10, 28), (15, 30), 3.5),
        (date(2026, 10, 28), (8, 0), 9.0),
        (date(2026, 10, 28), (20, 0), 0.0),
        (date(2026, 10, 27), (15, 30), 0.0),
        (date(2026, 10, 29), (15, 30), 9.0),
    ],
)
def test_horas_restantes_do_expediente(dia, hora, esperado):
    agora = datetime(2026, 10, 28, *hora, tzinfo=TZ_SP)
    assert horas_restantes(dia, agora, time(10, 0), time(19, 0)) == esperado
