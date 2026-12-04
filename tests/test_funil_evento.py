"""Testes de `dominios/funil/evento.py` — regras do Funil de Evento (Imersão)."""
from __future__ import annotations

import dataclasses
from datetime import date, datetime

from app.dominios.funil import evento
from app.fontes import banco
from app.periodo import TZ_SP


def test_data_do_evento_e_o_dia_em_sao_paulo():
    assert evento.data_do_evento_sp("2026-12-02T16:00:00+00:00") == date(2026, 12, 2)
    assert evento.data_do_evento_sp("2026-12-03T01:00:00+00:00") == date(2026, 12, 2)
    assert evento.data_do_evento_sp("2026-11-18T22:00:00") == date(2026, 11, 18)


def test_etiqueta_do_evento_casa_sem_maiuscula_acento_e_com_ano_opcional():
    etiquetas = {
        130: "imersão_02/12",
        157: "Imersão_08/12",
        189: "IMERSÃO_17/11",
        161: "Imersão_23/09/2026",
        162: "Imersão_02/12/2025",
        128: "Prosp_Evento",
        152: "CONFRARIA_02/12",
    }
    assert evento.ids_etiquetas_do_evento(etiquetas, date(2026, 12, 2)) == {130}
    assert evento.ids_etiquetas_do_evento(etiquetas, date(2026, 11, 17)) == {189}
    assert evento.ids_etiquetas_do_evento(etiquetas, date(2026, 9, 23)) == {161}


def test_conta_negocios_da_etiqueta_por_estagio_e_vendas_pelos_ganhos_do_pipeline():
    ids = {130}
    estagios = {"inscritos": 7, "onboarding_agendado": 44, "onboarding_realizado": 46}
    negocios = [
        {"stage_id": 7, "status": "open", "label_ids": [130]},
        {"stage_id": 7, "status": "open", "label_ids": [999]},
        {"stage_id": 44, "status": "open", "label_ids": [130, 5]},
        {"stage_id": 46, "status": "open", "label_ids": [130]},
        {"stage_id": 46, "status": "open", "label_ids": None},
        {"stage_id": 50, "status": "won", "label_ids": [130]},
        {"stage_id": 50, "status": "won", "label_ids": [999]},
        {"stage_id": 50, "status": "lost", "label_ids": [130]},
    ]
    assert evento.contar_pipedrive_evento(ids, negocios, estagios) == {
        "inscritos": 1,
        "onboarding_agendado": 1,
        "onboarding_realizado": 1,
        "vendas": 1,
    }


def test_inscritos_por_origem_contam_todo_negocio_com_a_etiqueta_da_imersao_e_da_origem(monkeypatch):
    from app.dominios.funil import pipedrive

    monkeypatch.setattr(
        pipedrive,
        "settings",
        dataclasses.replace(
            pipedrive.settings,
            pipe_id_etiqueta_negocio_linkedin=101,
            pipe_id_etiqueta_negocio_instagram=127,
            pipe_id_etiqueta_negocio_indicacao=102,
        ),
    )
    negocios = [
        # qualquer estágio e status conta
        {"stage_id": 7, "status": "open", "label_ids": [130, 101]},
        {"stage_id": 44, "status": "open", "label_ids": [130, 101]},
        {"stage_id": 50, "status": "won", "label_ids": [130, 127]},
        # duas origens: conta nas duas
        {"stage_id": 7, "status": "open", "label_ids": [130, 127, 102]},
        # sem etiqueta da imersão
        {"stage_id": 7, "status": "open", "label_ids": [101]},
        # imersão sem origem
        {"stage_id": 7, "status": "open", "label_ids": [130]},
        {"stage_id": 7, "status": "open", "label_ids": None},
    ]
    assert evento.contar_inscritos_por_origem({130}, negocios) == {"linkedin": 2, "instagram": 2, "indicacao": 1}


def test_buscar_inscritos_por_origem_le_o_pipeline_principal_pela_etiqueta_da_imersao(monkeypatch):
    from app.dominios.funil import pipedrive

    monkeypatch.setattr(
        evento, "settings", dataclasses.replace(evento.settings, pipe_id_pipeline_principal=3, cache_ttl_metricas_segundos=0)
    )
    monkeypatch.setattr(pipedrive, "settings", dataclasses.replace(pipedrive.settings, pipe_id_etiqueta_negocio_linkedin=101))
    monkeypatch.setattr(evento.api, "etiquetas_de_negocio", lambda: {130: "imersão_02/12", 131: "imersão_30/03"})
    monkeypatch.setattr(
        evento.api,
        "negocios_atuais_no_pipeline",
        lambda id_pipeline: [{"label_ids": [130, 101]}, {"label_ids": [131, 101]}] if id_pipeline == 3 else [],
    )

    assert evento.buscar_inscritos_por_origem(date(2026, 12, 2)) == {"linkedin": 1, "instagram": 0, "indicacao": 0}
    # sem etiqueta da imersão no Pipedrive: zerado
    assert evento.buscar_inscritos_por_origem(date(2026, 5, 5)) == {"linkedin": 0, "instagram": 0, "indicacao": 0}


def test_almoco_pago_conta_198_ou_199_so_com_a_etiqueta_do_evento():
    ids = {130}
    chave = "k"
    realizados = [
        {"label_ids": [130], "custom_fields": {"k": [198]}},
        {"label_ids": [130], "custom_fields": {"k": [199]}},
        {"label_ids": [130], "custom_fields": {"k": [198, 201]}},
        {"label_ids": [130], "custom_fields": {"k": [200]}},
        {"label_ids": [130], "custom_fields": {"k": None}},
        {"label_ids": [130]},
        {"label_ids": [999], "custom_fields": {"k": [198]}},
    ]
    assert evento.contar_almocos_pagos(ids, realizados, chave) == 3


def test_buscar_pipedrive_evento_le_o_pipeline_principal_inteiro_pela_etiqueta(monkeypatch):
    monkeypatch.setattr(
        evento,
        "settings",
        dataclasses.replace(
            evento.settings,
            pipe_id_pipeline_principal=3,
            pipe_id_inscrito_pipeline_principal=7,
            pipe_id_onboarding_agendado_pipeline_principal=44,
            pipe_id_onboarding_realizado_pipeline_principal=46,
            cache_ttl_metricas_segundos=0,
        ),
    )
    monkeypatch.setattr(evento.api, "etiquetas_de_negocio", lambda: {130: "imersão_02/12", 131: "imersão_30/03"})
    pipelines_pedidos = []

    def no_pipeline(id_pipeline):
        pipelines_pedidos.append(id_pipeline)
        return [
            {"stage_id": 7, "status": "open", "label_ids": [130]},
            {"stage_id": 7, "status": "open", "label_ids": [130, 5]},
            {"stage_id": 7, "status": "open", "label_ids": [131]},
            {"stage_id": 44, "status": "open", "label_ids": [130]},
            {"stage_id": 46, "status": "open", "label_ids": [131]},
            {"stage_id": 50, "status": "won", "label_ids": [130]},
        ]

    monkeypatch.setattr(evento.api, "negocios_atuais_no_pipeline", no_pipeline)

    assert evento.buscar_pipedrive_evento(date(2026, 12, 2)) == {
        "inscritos": 2, "onboarding_agendado": 1, "onboarding_realizado": 0, "vendas": 1,
    }
    assert evento.buscar_pipedrive_evento(date(2026, 3, 30)) == {
        "inscritos": 1, "onboarding_agendado": 0, "onboarding_realizado": 1, "vendas": 0,
    }
    assert pipelines_pedidos == [3, 3]


def test_pipeline_principal_e_buscado_uma_vez_para_funil_e_almocos(monkeypatch):
    from app import cache

    cache.invalidar()
    monkeypatch.setattr(
        evento,
        "settings",
        dataclasses.replace(
            evento.settings, pipe_id_pipeline_principal=3, pipe_id_campo_almoco="k", cache_ttl_metricas_segundos=60
        ),
    )
    monkeypatch.setattr(evento.api, "etiquetas_de_negocio", lambda: {130: "imersão_02/12"})
    chamadas = []
    monkeypatch.setattr(evento.api, "negocios_atuais_no_pipeline", lambda i: chamadas.append(i) or [])

    evento.buscar_pipedrive_evento(date(2026, 12, 2))
    evento.buscar_almocos_pagos(date(2026, 12, 2))

    assert chamadas == [3]
    cache.invalidar()


def test_buscar_almocos_pagos_le_o_pipeline_principal_inteiro(monkeypatch):
    monkeypatch.setattr(
        evento,
        "settings",
        dataclasses.replace(
            evento.settings, pipe_id_pipeline_principal=3, pipe_id_campo_almoco="k", cache_ttl_metricas_segundos=0
        ),
    )
    monkeypatch.setattr(evento.api, "etiquetas_de_negocio", lambda: {130: "imersão_02/12", 131: "imersao_09/12"})
    pipelines_pedidos = []

    def no_pipeline(id_pipeline):
        pipelines_pedidos.append(id_pipeline)
        return [
            {"stage_id": 7, "label_ids": [130], "custom_fields": {"k": [198]}},
            {"stage_id": 46, "label_ids": [130], "custom_fields": {"k": [199]}},
            {"stage_id": 46, "label_ids": [130], "custom_fields": {"k": [200]}},
            {"stage_id": 46, "label_ids": [131], "custom_fields": {"k": [198]}},
        ]

    monkeypatch.setattr(evento.api, "negocios_atuais_no_pipeline", no_pipeline)

    assert evento.buscar_almocos_pagos(date(2026, 12, 2)) == 2
    assert pipelines_pedidos == [3]


def test_pipedrive_fora_do_ar_zera_e_registra_falha(monkeypatch):
    def fora():
        raise evento.api.PipedriveIndisponivel("timeout")

    monkeypatch.setattr(evento.api, "etiquetas_de_negocio", fora)
    banco.iniciar_registro_de_falhas()

    resultado = evento.buscar_pipedrive_evento(date(2026, 12, 2))

    assert resultado == {"inscritos": 0, "onboarding_agendado": 0, "onboarding_realizado": 0, "vendas": 0}
    assert banco.tabelas_com_falha() == ["pipedrive"]


def test_almocos_pagos_com_pipedrive_fora_do_ar_zera_e_registra_falha(monkeypatch):
    monkeypatch.setattr(
        evento,
        "settings",
        dataclasses.replace(
            evento.settings,
            pipe_id_pipeline_principal=3,
            pipe_id_campo_almoco="k",
        ),
    )

    def fora():
        raise evento.api.PipedriveIndisponivel("fora")

    monkeypatch.setattr(evento.api, "etiquetas_de_negocio", fora)
    banco.iniciar_registro_de_falhas()

    resultado = evento.buscar_almocos_pagos(date(2026, 12, 2))

    assert resultado == 0
    assert "pipedrive" in banco.tabelas_com_falha()
