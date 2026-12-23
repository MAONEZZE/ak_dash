import dataclasses
import threading
from datetime import datetime

import httpx
import pytest

from app.fontes import banco, pipedrive
from app.periodo import TZ_SP


@pytest.fixture(autouse=True)
def _configurado(monkeypatch):
    monkeypatch.setattr(
        pipedrive,
        "settings",
        dataclasses.replace(
            pipedrive.settings,
            pipe_token="tok",
            pipe_base_url_v2="https://x.pipedrive.com/api/v2",
            pipe_base_url_v1="https://x.pipedrive.com/api/v1",
        ),
    )


def _resposta(corpo):
    return httpx.Response(200, json=corpo, request=httpx.Request("GET", "https://x.pipedrive.com"))


def test_negocios_no_estagio_pagina_pelo_cursor(monkeypatch):
    chamadas = []
    respostas = [
        _resposta({"data": [{"id": 1}], "additional_data": {"next_cursor": "c2"}}),
        _resposta({"data": [{"id": 2}], "additional_data": {"next_cursor": None}}),
    ]

    def _get(url, params=None, headers=None, **kwargs):
        chamadas.append((url, params, headers))
        return respostas.pop(0)

    monkeypatch.setattr(pipedrive.httpx, "get", _get)

    negocios = pipedrive.negocios_no_estagio(11, datetime(2026, 11, 1, tzinfo=TZ_SP))

    assert negocios == [{"id": 1}, {"id": 2}]
    assert chamadas[0][0] == "https://x.pipedrive.com/api/v2/deals"
    assert chamadas[0][1] == {"stage_id": "11", "updated_since": "2026-11-01T03:00:00Z", "limit": "500"}
    assert chamadas[1][1]["cursor"] == "c2"
    assert chamadas[0][2] == {"x-api-token": "tok"}


def test_negocios_atuais_no_pipeline_pede_so_o_pipeline_e_pagina_pelo_cursor(monkeypatch):
    chamadas = []
    respostas = [
        _resposta({"data": [{"id": 1}], "additional_data": {"next_cursor": "c2"}}),
        _resposta({"data": [{"id": 2}], "additional_data": {"next_cursor": None}}),
    ]

    def _get(url, params=None, headers=None, **kwargs):
        chamadas.append((url, params))
        return respostas.pop(0)

    monkeypatch.setattr(pipedrive.httpx, "get", _get)

    negocios = pipedrive.negocios_atuais_no_pipeline(1)

    assert negocios == [{"id": 1}, {"id": 2}]
    assert chamadas[0][1] == {"pipeline_id": "1", "limit": "500"}
    assert chamadas[1][1]["cursor"] == "c2"


def test_negocios_criados_desde_para_no_primeiro_anterior_ao_inicio(monkeypatch):
    chamadas = []
    respostas = [
        _resposta({"data": [{"id": 3, "add_time": "2026-11-02T12:00:00Z"}, {"id": 2, "add_time": "2026-11-01T03:00:00Z"}], "additional_data": {"next_cursor": "c2"}}),
        _resposta({"data": [{"id": 1, "add_time": "2026-11-01T02:59:59Z"}, {"id": 0, "add_time": "2026-10-20T10:00:00Z"}], "additional_data": {"next_cursor": "c3"}}),
    ]

    def _get(url, params=None, headers=None, **kwargs):
        chamadas.append((url, params, headers))
        if not respostas:
            raise AssertionError("não devia pedir mais páginas")
        return respostas.pop(0)

    monkeypatch.setattr(pipedrive.httpx, "get", _get)

    negocios = pipedrive.negocios_criados_desde(datetime(2026, 11, 1, tzinfo=TZ_SP))

    assert [n["id"] for n in negocios] == [3, 2]
    assert len(chamadas) == 2
    assert chamadas[0][1] == {"sort_by": "add_time", "sort_direction": "desc", "limit": "500"}


def test_etiquetas_das_pessoas_em_lotes_de_100(monkeypatch):
    chamadas = []

    def _get(url, params=None, headers=None, **kwargs):
        chamadas.append((url, params))
        ids = params["ids"].split(",")
        corpo = {
            "data": [{"id": int(i), "label_ids": None if i == "7" else [int(i) * 10]} for i in ids],
            "additional_data": {"next_cursor": None},
        }
        return _resposta(corpo)

    monkeypatch.setattr(pipedrive.httpx, "get", _get)

    resultado = pipedrive.etiquetas_das_pessoas(list(range(1, 151)) + [7, 7])

    assert [c[0] for c in chamadas] == ["https://x.pipedrive.com/api/v2/persons"] * 2
    # Lotes rodam em paralelo: a ordem das chamadas não é fixa.
    assert sorted(c[1]["ids"] for c in chamadas) == sorted(
        [",".join(str(i) for i in range(1, 101)), ",".join(str(i) for i in range(101, 151))]
    )
    assert len(resultado) == 150
    assert resultado[1] == (10,)
    assert resultado[150] == (1500,)
    assert resultado[7] == ()

    chamadas.clear()
    assert pipedrive.etiquetas_das_pessoas([]) == {}
    assert chamadas == []


def test_etiquetas_dos_negocios_em_lotes_de_100(monkeypatch):
    chamadas = []

    def _get(url, params=None, headers=None, **kwargs):
        chamadas.append((url, params))
        ids = params["ids"].split(",")
        corpo = {
            "data": [{"id": int(i), "label_ids": None if i == "7" else [int(i) * 10]} for i in ids],
            "additional_data": {"next_cursor": None},
        }
        return _resposta(corpo)

    monkeypatch.setattr(pipedrive.httpx, "get", _get)

    resultado = pipedrive.etiquetas_dos_negocios(list(range(1, 151)) + [7, 7])

    assert [c[0] for c in chamadas] == ["https://x.pipedrive.com/api/v2/deals"] * 2
    # Lotes rodam em paralelo: a ordem das chamadas não é fixa.
    assert sorted(c[1]["ids"] for c in chamadas) == sorted(
        [",".join(str(i) for i in range(1, 101)), ",".join(str(i) for i in range(101, 151))]
    )
    assert len(resultado) == 150
    assert resultado[1] == (10,)
    assert resultado[7] == ()

    chamadas.clear()
    assert pipedrive.etiquetas_dos_negocios([]) == {}
    assert chamadas == []


def test_lotes_de_etiquetas_sao_pedidos_ao_mesmo_tempo(monkeypatch):
    # Os 3 lotes só passam da barreira se estiverem esperando juntos; em sequência, a barreira estoura.
    barreira = threading.Barrier(3, timeout=2)

    def _get(url, params=None, headers=None, **kwargs):
        barreira.wait()
        ids = params["ids"].split(",")
        return _resposta({"data": [{"id": int(i), "label_ids": [1]} for i in ids], "additional_data": {}})

    monkeypatch.setattr(pipedrive.httpx, "get", _get)

    assert len(pipedrive.etiquetas_das_pessoas(list(range(1, 251)))) == 250


def test_lote_de_etiquetas_recusado_por_limite_espera_e_tenta_de_novo(monkeypatch):
    monkeypatch.setattr(pipedrive, "ESPERA_429_SEGUNDOS", 0)
    tentativas = []

    def _get(url, params=None, headers=None, **kwargs):
        tentativas.append(1)
        if len(tentativas) == 1:
            requisicao = httpx.Request("GET", url)
            return httpx.Response(429, request=requisicao)
        return _resposta({"data": [{"id": 5, "label_ids": [9]}], "additional_data": {}})

    monkeypatch.setattr(pipedrive.httpx, "get", _get)

    assert pipedrive.etiquetas_dos_negocios([5]) == {5: (9,)}
    assert len(tentativas) == 2


def test_etiquetas_de_negocio_le_as_opcoes_do_campo_label_na_v1(monkeypatch):
    chamadas = []

    def _get(url, params=None, headers=None, **kwargs):
        chamadas.append(url)
        return _resposta({"data": [{"key": "title"}, {"key": "label", "options": [{"id": 130, "label": "imersão_02/12"}, {"id": 189, "label": "IMERSÃO_17/11"}]}]})

    monkeypatch.setattr(pipedrive.httpx, "get", _get)

    assert pipedrive.etiquetas_de_negocio() == {130: "imersão_02/12", 189: "IMERSÃO_17/11"}
    assert chamadas == ["https://x.pipedrive.com/api/v1/dealFields"]


def test_sem_configuracao_ou_com_erro_sobe_pipedrive_indisponivel(monkeypatch):
    monkeypatch.setattr(pipedrive, "settings", dataclasses.replace(pipedrive.settings, pipe_token=None))

    def _nao_deve_chamar(url, params=None, headers=None, **kwargs):
        raise AssertionError("httpx.get não devia ser chamado sem configuração")

    monkeypatch.setattr(pipedrive.httpx, "get", _nao_deve_chamar)

    with pytest.raises(pipedrive.PipedriveIndisponivel):
        pipedrive.negocios_no_estagio(11, datetime(2026, 11, 1, tzinfo=TZ_SP))

    monkeypatch.setattr(pipedrive, "settings", dataclasses.replace(pipedrive.settings, pipe_token="tok", pipe_base_url_v2="https://x.pipedrive.com/api/v2"))

    monkeypatch.setattr(
        pipedrive.httpx,
        "get",
        lambda url, params=None, headers=None, **kwargs: httpx.Response(401, json={"success": False}, request=httpx.Request("GET", "https://x.pipedrive.com")),
    )

    with pytest.raises(pipedrive.PipedriveIndisponivel):
        pipedrive.negocios_no_estagio(11, datetime(2026, 11, 1, tzinfo=TZ_SP))

    def _timeout(url, params=None, headers=None, **kwargs):
        raise httpx.ReadTimeout("lento")

    monkeypatch.setattr(pipedrive.httpx, "get", _timeout)

    with pytest.raises(pipedrive.PipedriveIndisponivel):
        pipedrive.negocios_no_estagio(11, datetime(2026, 11, 1, tzinfo=TZ_SP))


def test_ou_vazio_devolve_o_vazio_e_registra_falha_quando_o_pipedrive_cai():
    def _fora():
        raise pipedrive.PipedriveIndisponivel("fora")

    banco.iniciar_registro_de_falhas()
    antes = banco.falhas_na_thread()

    resultado = pipedrive.ou_vazio(_fora, {"x": 0}, "Pipedrive indisponível — teste")

    assert resultado == {"x": 0}
    assert banco.tabelas_com_falha() == ["pipedrive"]
    assert banco.falhas_na_thread() == antes + 1


def test_ou_vazio_devolve_o_resultado_sem_registrar_falha_quando_da_certo():
    banco.iniciar_registro_de_falhas()
    antes = banco.falhas_na_thread()

    resultado = pipedrive.ou_vazio(lambda: [1, 2], [], "msg")

    assert resultado == [1, 2]
    assert banco.tabelas_com_falha() == []
    assert banco.falhas_na_thread() == antes


def _mudanca(campo, de, para, quando):
    return {"object": "dealChange", "data": {"field_key": campo, "old_value": de, "new_value": para, "log_time": quando}}


def test_mudancas_de_estagio_pagina_filtra_stage_id_e_espera_no_limite_de_taxa(monkeypatch):
    chamadas = []
    respostas = [
        httpx.Response(429, json={}, request=httpx.Request("GET", "https://x.pipedrive.com")),
        _resposta({
            "data": [
                _mudanca("stage_id", "4", "3", "2026-01-27 04:59:57"),
                _mudanca("status", "open", "lost", "2026-01-29 14:58:33"),
                {"object": "note", "data": {}},
            ],
            "additional_data": {"pagination": {"more_items_in_collection": True, "next_start": 500}},
        }),
        _resposta({
            "data": [_mudanca("stage_id", "1", "4", "2026-01-27 04:52:43")],
            "additional_data": {"pagination": {"more_items_in_collection": False}},
        }),
    ]

    def _get(url, params=None, headers=None, **kwargs):
        chamadas.append((url, dict(params)))
        return respostas.pop(0)

    monkeypatch.setattr(pipedrive.httpx, "get", _get)
    esperas = []
    monkeypatch.setattr(pipedrive.time, "sleep", esperas.append)

    assert pipedrive.mudancas_de_estagio(13) == [
        {"de": 1, "para": 4, "em": "2026-01-27T04:52:43Z"},
        {"de": 4, "para": 3, "em": "2026-01-27T04:59:57Z"},
    ]
    assert esperas == [pipedrive.ESPERA_429_SEGUNDOS]
    assert [c[0] for c in chamadas] == ["https://x.pipedrive.com/api/v1/deals/13/flow"] * 3
    assert [c[1]["start"] for c in chamadas] == ["0", "0", "500"]


def test_pessoas_por_id_devolve_o_registro_inteiro(monkeypatch):
    def _get(url, params=None, headers=None, **kwargs):
        ids = params["ids"].split(",")
        return _resposta({"data": [{"id": int(i), "name": f"P{i}", "phones": []} for i in ids], "additional_data": {}})

    monkeypatch.setattr(pipedrive.httpx, "get", _get)
    assert pipedrive.pessoas_por_id([3, 3, 4]) == {3: {"id": 3, "name": "P3", "phones": []}, 4: {"id": 4, "name": "P4", "phones": []}}
