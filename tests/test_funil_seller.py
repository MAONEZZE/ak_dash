"""Testes de `dominios/funil/seller.py` — página Seller: Números Captados do mês por seller."""
from __future__ import annotations

from datetime import date

from app.dominios.funil import seller
from app.metas import Metas
from app.periodo import resolver_periodo


def test_montar_resposta_pagina_seller_soma_numeros_captados_do_banco_no_mes_e_hoje_com_a_meta():
    periodo = resolver_periodo("mes", "2026-11")
    sellers = [{"id": 4, "nome": "Duda", "imagem_url": None}, {"id": 13, "nome": "Lucas", "imagem_url": "l.png"}]
    linhas = [
        {"data": "2026-11-26", "id_user": 13, "metrica": "numeros_captados", "valor": 11},
        {"data": "2026-11-27", "id_user": 13, "metrica": "numeros_captados", "valor": 6},
        {"data": "2026-11-27", "id_user": 13, "metrica": "fups", "valor": 130},
        {"data": "2026-11-27", "id_user": 4, "metrica": "numeros_captados", "valor": 8},
        {"data": "2026-11-03", "id_user": 4, "metrica": "numeros_captados", "valor": None},
    ]
    metas = Metas({(13, "seller", "numeros_captados"): 21})
    hoje = date(2026, 11, 27)

    assert seller.montar_resposta_pagina_seller(periodo, sellers, linhas, metas, hoje) == {
        "periodo": {"granularidade": "mes", "inicio": "2026-11-01", "fim": "2026-11-30"},
        "sellers": [
            {"id_user": "4", "nome": "Duda", "imagem_url": None, "numeros_captados": 8, "numeros_captados_hoje": 8, "meta": 250},
            {"id_user": "13", "nome": "Lucas", "imagem_url": "l.png", "numeros_captados": 17, "numeros_captados_hoje": 6, "meta": 250},
        ],
    }


def _settings_com_etiquetas(monkeypatch):
    import dataclasses

    monkeypatch.setattr(
        seller,
        "settings",
        dataclasses.replace(seller.settings, pipe_id_etiqueta_negocio_linkedin=10, pipe_id_etiqueta_negocio_instagram=20),
    )


def test_sellers_por_etiqueta_liga_a_etiqueta_do_canal_ao_seller_dono_das_contas(monkeypatch):
    _settings_com_etiquetas(monkeypatch)
    contas = {
        "linkedin": [{"id": 1, "id_seller": 4}, {"id": 2, "id_seller": 4}],
        "instagram": [{"id": 3, "id_seller": 13}, {"id": 5, "id_seller": None}],
    }
    assert seller.sellers_por_etiqueta(contas) == {10: {4}, 20: {13}}


def test_sellers_por_etiqueta_ignora_canal_sem_seller_ou_sem_etiqueta_configurada(monkeypatch):
    import dataclasses

    monkeypatch.setattr(
        seller,
        "settings",
        dataclasses.replace(seller.settings, pipe_id_etiqueta_negocio_linkedin=None, pipe_id_etiqueta_negocio_instagram=20),
    )
    contas = {"linkedin": [{"id": 1, "id_seller": 4}], "instagram": [{"id": 3, "id_seller": None}]}
    assert seller.sellers_por_etiqueta(contas) == {}


def test_linhas_de_negocios_conta_cada_negocio_prosp_para_o_seller_no_dia_de_criacao_em_sp():
    por_etiqueta = {10: {4}, 20: {13}}
    negocios = [
        {"add_time": "2026-12-03T14:00:00Z", "label_ids": [10]},  # LinkedIn → Duda
        {"add_time": "2026-12-04T02:30:00Z", "label_ids": [20, 99]},  # 23h30 do dia 03 em SP → Lucas
        {"add_time": "2026-12-03T15:00:00Z", "label_ids": [99]},  # sem etiqueta de prospecção: não conta
        {"add_time": "2026-12-03T16:00:00Z", "label_ids": None},
        {"add_time": "2026-12-03T17:00:00Z", "label_ids": [10, 20]},  # as duas: conta para os dois
    ]
    assert seller.linhas_de_negocios(negocios, por_etiqueta) == [
        {"data": "2026-12-03", "id_user": 4, "metrica": "numeros_captados", "valor": 1},
        {"data": "2026-12-03", "id_user": 13, "metrica": "numeros_captados", "valor": 1},
        {"data": "2026-12-03", "id_user": 4, "metrica": "numeros_captados", "valor": 1},
        {"data": "2026-12-03", "id_user": 13, "metrica": "numeros_captados", "valor": 1},
    ]


def test_buscar_negocios_criados_com_pipedrive_fora_do_ar_devolve_vazio(monkeypatch):
    from app.fontes import pipedrive as api

    def fora_do_ar(inicio):
        raise api.PipedriveIndisponivel("caiu")

    monkeypatch.setattr(api, "negocios_criados_desde", fora_do_ar)
    monkeypatch.setattr(api.banco, "registrar_falha", lambda tabela: None)
    assert seller.buscar_negocios_criados(date(2026, 12, 1)) == []


def test_linhas_de_negocios_ignora_negocios_importados():
    """Importação em massa (origin "Import") não é captação: 172 negócios importados num dia viravam recorde diário."""
    por_etiqueta = {10: {4}}
    negocios = [
        {"add_time": "2026-01-27T04:23:43Z", "label_ids": [10], "origin": "Import"},
        {"add_time": "2026-01-27T04:23:44Z", "label_ids": [10], "origin": "Import"},
        {"add_time": "2026-12-03T14:00:00Z", "label_ids": [10], "origin": "ManuallyCreated"},
        {"add_time": "2026-12-03T15:00:00Z", "label_ids": [10], "origin": "API"},
    ]
    assert seller.linhas_de_negocios(negocios, por_etiqueta) == [
        {"data": "2026-12-03", "id_user": 4, "metrica": "numeros_captados", "valor": 1},
        {"data": "2026-12-03", "id_user": 4, "metrica": "numeros_captados", "valor": 1},
    ]
