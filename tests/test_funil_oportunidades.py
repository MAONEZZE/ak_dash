"""Testes de `dominios/funil/oportunidades.py` — 2ª página do card do ranking da /sdr."""
from __future__ import annotations

import dataclasses
from datetime import date

from app.dominios.funil import oportunidades, pipedrive as funil_pipedrive
from app.fontes import banco, pipedrive as api

HOJE = date(2026, 12, 18)


def _etiquetas(monkeypatch):
    monkeypatch.setattr(
        funil_pipedrive,
        "settings",
        dataclasses.replace(
            funil_pipedrive.settings,
            pipe_id_etiqueta_negocio_linkedin=10,
            pipe_id_etiqueta_negocio_instagram=20,
            pipe_id_etiqueta_negocio_indicacao=30,
        ),
    )


def test_lista_so_os_negocios_de_hoje_do_linkedin_e_do_instagram_do_mais_novo_ao_mais_antigo(monkeypatch):
    _etiquetas(monkeypatch)
    negocios = [
        {"id": 1, "title": "Negócio Ana", "person_id": 100, "label_ids": [10], "add_time": "2026-12-18T12:00:00Z"},
        {"id": 2, "title": "Negócio Bia", "person_id": 200, "label_ids": [20], "add_time": "2026-12-18T13:30:00Z"},
        # Indicação não é LinkedIn nem Instagram.
        {"id": 3, "title": "Indicado", "person_id": None, "label_ids": [30], "add_time": "2026-12-18T13:00:00Z"},
        # Sem etiqueta de origem.
        {"id": 4, "title": "Solto", "person_id": None, "label_ids": [], "add_time": "2026-12-18T13:00:00Z"},
        # Importação de planilha não é oportunidade nova.
        {"id": 5, "title": "Importado", "person_id": None, "label_ids": [10], "add_time": "2026-12-18T13:00:00Z", "origin": "Import"},
        # 02:30 UTC de 18/12 ainda é 17/12 em SP.
        {"id": 6, "title": "Ontem", "person_id": None, "label_ids": [10], "add_time": "2026-12-18T02:30:00Z"},
    ]
    pessoas = {
        100: {"id": 100, "name": "Ana Lima", "phones": [{"value": "", "primary": True}, {"value": " +55 11 90000-0001 ", "primary": False}]},
        200: {"id": 200, "name": "Bia Souza", "phones": [{"value": "11 2222", "primary": False}, {"value": "11 3333", "primary": True}]},
    }

    assert oportunidades.montar_oportunidades(negocios, pessoas, HOJE) == [
        {"id": "2", "nome": "Bia Souza", "telefone": "11 3333", "origem": "instagram", "criado_em": "2026-12-18T10:30:00-03:00"},
        {"id": "1", "nome": "Ana Lima", "telefone": "+55 11 90000-0001", "origem": "linkedin", "criado_em": "2026-12-18T09:00:00-03:00"},
    ]


def test_sem_pessoa_usa_o_titulo_do_negocio_e_fica_sem_telefone(monkeypatch):
    _etiquetas(monkeypatch)
    negocios = [{"id": 7, "title": "Lead do form", "person_id": 999, "label_ids": [20], "add_time": "2026-12-18T15:00:00Z"}]
    [linha] = oportunidades.montar_oportunidades(negocios, {}, HOJE)
    assert (linha["nome"], linha["telefone"]) == ("Lead do form", None)


def test_busca_as_pessoas_dos_negocios_e_pipedrive_fora_do_ar_vira_lista_vazia_com_aviso(monkeypatch):
    _etiquetas(monkeypatch)
    pedidos = []
    monkeypatch.setattr(
        api,
        "negocios_criados_desde",
        lambda inicio: [{"id": 1, "title": "X", "person_id": 100, "label_ids": [10], "add_time": "2026-12-18T12:00:00Z"}],
    )

    def pessoas(ids):
        pedidos.append(ids)
        return {100: {"name": "Ana", "phones": [{"value": "1", "primary": True}]}}

    monkeypatch.setattr(api, "pessoas_por_id", pessoas)
    assert [o["nome"] for o in oportunidades.buscar_oportunidades_do_dia(HOJE)] == ["Ana"]
    assert pedidos == [[100]]

    def fora(inicio):
        raise api.PipedriveIndisponivel("caiu")

    monkeypatch.setattr(api, "negocios_criados_desde", fora)
    banco.iniciar_registro_de_falhas()
    assert oportunidades.buscar_oportunidades_do_dia(HOJE) == []
    assert "pipedrive" in banco.tabelas_com_falha()
