"""Smoke test de integração: sobe o app de verdade (TestClient) e bate em

cada rota — pega erro de fiação (import errado, nome de setting trocado,
etc.) que os testes unitários por módulo não veem porque nunca passam pelas
rotas do FastAPI. Toda I/O de banco é substituída por `query()` monkeypatched.
"""
from __future__ import annotations

import dataclasses
import threading
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import cache
from app import workers
from app.auth import exigir_usuario
from app.dominios.funil import evento as funil_evento_mod
from app.dominios.funil import pipedrive as funil_pipedrive_mod
from app.dominios.funil import seller as funil_seller_mod
from app.dominios.funil.pipedrive import DadosPipedrive, Fato, FatoOrigem
from app.dominios.geral import rotas as geral_rotas_mod
from app.fontes import banco as fontes_banco_mod
from app.fontes import pipedrive as fonte_pipedrive_mod
from app.fontes import postgres
from app.fontes import supabase as fontes_supabase_mod
from app.main import app

_BUSCAR_PIPEDRIVE_REAL = funil_pipedrive_mod.buscar_pipedrive

# Pessoas vêm de `dash2.users` + `dash2.user_cargos` (um vínculo por cargo).
_USERS = [
    {"id": 9, "nome": "Nathan", "email": "nathan@x.com", "imagem_url": None, "active": True},
    {"id": 1, "nome": "Jacob", "email": "jacob@x.com", "imagem_url": None, "active": True},
]
_USER_CARGOS = [{"id_user": 9, "cargo": "sdr"}, {"id_user": 1, "cargo": "closer"}]

_CONTAS = [{"id": 1, "nome": "Jacob", "id_seller": None}]


def _fake_query(tabela, filtros=None, schema="dash", colunas="*", **kwargs):
    if tabela == "users":
        return _USERS
    if tabela == "user_cargos":
        return _USER_CARGOS
    if tabela == "contas_funil":
        return _CONTAS
    if tabela == "metricas_funil_sdr":
        return [
            {"id_user": 9, "data": "2026-11-03", "abordagens": 12, "respondidos": 5, "inscricoes_realizadas": 3, "indicacoes": 2, "reunioes_agendadas": 1}
        ]
    if tabela == "metas_funil_sdr":
        return [{"metrica": "inscricoes_realizadas", "periodo": "mes", "id_user": None, "valor": 88}]
    if tabela == "metricas_contas":
        return [
            {
                "id_conta": 1,
                "data": "2026-11-02",
                "conexoes_enviadas": 43,
                "conexoes_aceitas": None,
                "mensagens_abordagem": None,
                "abordagens": None,
                "follows_abordagem": None,
                "respondidos": None,
                "in_mails": None,
                "fups": None,
                "numeros_captados": None,
                "indicacoes": None,
            }
        ]
    return []


def _sobrescrever_query(monkeypatch) -> None:
    monkeypatch.setattr(fontes_banco_mod, "query", _fake_query)


@pytest.fixture(autouse=True)
def _postgres_pelos_fakes(monkeypatch):
    # supabase.py lê do Postgres; os fakes destes testes continuam no nível de tabela; filtros = parâmetros do SQL
    monkeypatch.setattr(postgres, "consultar", lambda sql, params=(), *, tabela: fontes_banco_mod.query(tabela, list(params) or None))
    monkeypatch.setattr(postgres, "upsert", lambda tabela, linhas, on_conflict: fontes_banco_mod.upsert(tabela, linhas, on_conflict))


def _client(monkeypatch) -> TestClient:
    _sobrescrever_query(monkeypatch)
    monkeypatch.setattr(funil_pipedrive_mod, "buscar_pipedrive", lambda inicio, fim: funil_pipedrive_mod.VAZIO)
    monkeypatch.setattr(funil_evento_mod, "buscar_pipedrive_evento", lambda data_evento: dict(funil_evento_mod.ZERADO))
    monkeypatch.setattr(funil_evento_mod, "buscar_almocos_pagos", lambda data_evento: 0)
    monkeypatch.setattr(funil_seller_mod, "buscar_negocios_criados", lambda desde: [])
    cache.invalidar()
    app.dependency_overrides[exigir_usuario] = lambda: {"sub": "dev"}
    client = TestClient(app)
    return client


def test_saude():
    assert TestClient(app).get("/saude").status_code == 200


def test_saude_mostra_status_dos_workers(monkeypatch):
    w = workers.Worker(workers.SDRS, "ID", lambda _id: [])
    w.status = {"ultima_leitura_ok": "2026-10-27T10:00:00-03:00", "ultimo_erro": None}
    monkeypatch.setattr(workers, "ATIVOS", [w])
    monkeypatch.setattr(workers, "MOTIVO_INATIVOS", None)
    resposta = TestClient(app).get("/saude")
    assert resposta.status_code == 200
    assert resposta.json() == {
        "status": "ok",
        "workers": {"sdrs": {"ultima_leitura_ok": "2026-10-27T10:00:00-03:00", "ultimo_erro": None}},
        "workers_motivo": None,
    }


def test_saude_mostra_motivo_dos_workers_inativos(monkeypatch):
    monkeypatch.setattr(workers, "ATIVOS", [])
    monkeypatch.setattr(workers, "MOTIVO_INATIVOS", "GOOGLE_SERVICE_ACCOUNT_JSON ausente ou ilegível no .env")
    resposta = TestClient(app).get("/saude")
    assert resposta.status_code == 200
    assert resposta.json() == {
        "status": "ok",
        "workers": {},
        "workers_motivo": "GOOGLE_SERVICE_ACCOUNT_JSON ausente ou ilegível no .env",
    }


def test_lifespan_inicia_e_para_os_workers(monkeypatch):
    eventos: list[threading.Event] = []
    monkeypatch.setattr(workers, "iniciar", lambda config: eventos.append(threading.Event()) or eventos[-1])

    with TestClient(app) as client:
        client.get("/saude")

    assert len(eventos) == 1
    assert eventos[0].is_set() is True


def test_pessoas_200(monkeypatch):
    resposta = _client(monkeypatch).get("/pessoas")
    assert resposta.status_code == 200
    assert len(resposta.json()) == 2


def test_comercial_sdr_200(monkeypatch):
    resposta = _client(monkeypatch).get("/comercial/sdr", params={"granularidade": "mes", "periodo": "2026-09"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["periodo"]["inicio"] == "2026-09-01"
    assert len(corpo["pessoas"]) == 1  # só o Nathan é sdr
    assert set(corpo["dias_uteis"]) == {"decorridos", "total"}


def test_comercial_sdr_devolve_metricas_time_com_os_indicadores(monkeypatch):
    resposta = _client(monkeypatch).get("/comercial/sdr", params={"granularidade": "mes", "periodo": "2026-09"})
    assert resposta.status_code == 200
    metricas_time = resposta.json()["metricas_time"]
    assert len(metricas_time) == 5
    chaves = {"metrica", "nome_exibicao", "meta_periodo", "realizado", "pct_atingimento", "falta_folga", "horas_restantes", "media_necessaria", "previsao"}
    for item in metricas_time:
        assert set(item) == chaves


def test_comercial_closer_200(monkeypatch):
    resposta = _client(monkeypatch).get("/comercial/closer", params={"granularidade": "mes", "periodo": "2026-09"})
    assert resposta.status_code == 200


def test_comercial_seller_200_so_com_metricas_de_seller(monkeypatch):
    monkeypatch.setattr(f"{__name__}._USER_CARGOS", [*_USER_CARGOS, {"id_user": 9, "cargo": "seller"}])
    resposta = _client(monkeypatch).get("/comercial/seller", params={"granularidade": "mes", "periodo": "2026-09"})
    assert resposta.status_code == 200
    pessoas = resposta.json()["pessoas"]
    assert [p["nome"] for p in pessoas] == ["Nathan"]
    assert [m["metrica"] for m in pessoas[0]["metricas"]] == ["fups", "numeros_captados", "indicacoes"]


def test_comercial_400_parametro_invalido(monkeypatch):
    resposta = _client(monkeypatch).get("/comercial/sdr", params={"granularidade": "mes", "periodo": "2026-13"})
    assert resposta.status_code == 400
    assert resposta.json()["erro"]["codigo"] == "parametro_invalido"


def test_geral_200_periodo_atual(monkeypatch):
    resposta = _client(monkeypatch).get("/geral")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert len(corpo["cards"]) == 6
    assert corpo["termometro"]["meta"] == 380_000
    assert corpo["eventos"] == []  # `events` vazia no fake de query
    assert len(corpo["pessoas"]) == 2


def test_geral_400_periodo_invalido(monkeypatch):
    resposta = _client(monkeypatch).get("/geral", params={"periodo": "2026-99"})
    assert resposta.status_code == 400


def test_financeiro_200_periodo_atual(monkeypatch):
    resposta = _client(monkeypatch).get("/financeiro", params={"granularidade": "mes"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["notas"] == []  # `notas_financeiro` vazia no fake de query


def test_financeiro_400_periodo_inteiramente_no_futuro(monkeypatch):
    # `hoje_sp()` é real (não mockado) — dezembro de qualquer ano futuro
    # próximo cai sempre depois de hoje.
    resposta = _client(monkeypatch).get("/financeiro", params={"granularidade": "mes", "periodo": "2099-12"})
    assert resposta.status_code == 400
    assert resposta.json()["erro"]["codigo"] == "periodo_no_futuro"


def test_sem_token_401(monkeypatch):
    _sobrescrever_query(monkeypatch)
    cache.invalidar()
    app.dependency_overrides.pop(exigir_usuario, None)
    resposta = TestClient(app).get("/geral")
    assert resposta.status_code == 401


def test_geral_em_dia_busca_faturamento_do_dia_e_do_mes_corrente(monkeypatch):
    """Cards escuros (Faturamento/Liquidado) são sempre do MÊS; o resto da
    página segue o recorte pedido — então sob `dia` a rota faz DUAS consultas a
    `notas_financeiro`, uma por intervalo."""
    inicios: list = []

    def query_espiã(tabela, filtros=None, schema="dash", colunas="*", **kwargs):
        if tabela == "notas_financeiro":
            inicios.append(filtros[2])  # parâmetros do SQL: [1º do mês, fim, início, fim]; o início filtra data_referencia
        return _fake_query(tabela, filtros, schema, colunas, **kwargs)

    monkeypatch.setattr(fontes_banco_mod, "query", query_espiã)
    cache.invalidar()
    app.dependency_overrides[exigir_usuario] = lambda: {"sub": "dev"}

    # Data fixa: no dia 1º os dois intervalos coincidiriam e a rota reaproveita
    # a mesma consulta — o cenário que interessa é um dia no meio do mês.
    monkeypatch.setattr(geral_rotas_mod, "hoje_sp", lambda: date(2026, 9, 14))

    resposta = TestClient(app).get("/geral", params={"granularidade": "dia"})
    assert resposta.status_code == 200

    assert len(inicios) == 2
    assert date(2026, 9, 14) in inicios  # tabela/pódios: só o dia
    assert date(2026, 9, 1) in inicios  # cards escuros: o mês


def test_funil_linkedin_200_com_contas_do_periodo(monkeypatch):
    resposta = _client(monkeypatch).get("/funil/linkedin", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["periodo"] == {"granularidade": "mes", "inicio": "2026-11-01", "fim": "2026-11-30"}
    assert corpo["contas"] == [
        {
            "id_conta": "1",
            "nome": "Jacob",
            "metricas": {
                "conexoes_enviadas": 43,
                "conexoes_aceitas": 0,
                "mensagens_abordagem": 0,
                "abordagens": 0,
                "follows_abordagem": 0,
                "respondidos": 0,
                "in_mails": 0,
                "fups": 0,
                "numeros_captados": 0,
                "indicacoes": 0,
            },
            "serie": [
                {
                    "data": "2026-11-02",
                    "metricas": {
                        "conexoes_enviadas": 43,
                        "conexoes_aceitas": 0,
                        "mensagens_abordagem": 0,
                        "abordagens": 0,
                        "follows_abordagem": 0,
                        "respondidos": 0,
                        "in_mails": 0,
                        "fups": 0,
                        "numeros_captados": 0,
                        "indicacoes": 0,
                    },
                }
            ],
        }
    ]
    assert corpo["avisos"] == []
    assert set(corpo) == {"periodo", "avisos", "contas", "sem_conta", "numeros_captados_total", "meta_numeros_captados"}
    assert corpo["sem_conta"] == {k: 0 for k in corpo["contas"][0]["metricas"]}


def test_funil_linkedin_numeros_captados_vem_do_pipedrive(monkeypatch):
    cliente = _client(monkeypatch)
    chamadas = []
    monkeypatch.setattr(
        funil_pipedrive_mod,
        "buscar_pipedrive",
        lambda inicio, fim: chamadas.append((inicio, fim))
        or DadosPipedrive(
            [Fato("numeros_captados", "linkedin", 1, 501, "2026-11-02"), Fato("numeros_captados", "linkedin", 1, 502, "2026-11-03")],
            {501: (55,)},
        ),
    )
    monkeypatch.setenv("PIPE_ID_ETIQUETA_PESSOA_LINKEDIN_JACOB", "55")

    corpo = cliente.get("/funil/linkedin", params={"granularidade": "mes", "periodo": "2026-11"}).json()

    assert corpo["contas"][0]["metricas"]["numeros_captados"] == 1
    assert corpo["contas"][0]["metricas"]["conexoes_enviadas"] == 43  # planilha continua
    assert corpo["contas"][0]["serie"][0]["metricas"]["numeros_captados"] == 1
    assert corpo["sem_conta"]["numeros_captados"] == 1
    assert chamadas == [(date(2026, 11, 1), date(2026, 11, 30))]


def test_funil_no_mes_inteiro_meta_de_numeros_captados_e_a_fixa_de_cada_canal(monkeypatch):
    from app.dominios.funil import rotas as funil_rotas_mod

    monkeypatch.setattr(
        funil_rotas_mod, "settings", dataclasses.replace(funil_rotas_mod.settings, meta_num_captados_mes=250)
    )
    monkeypatch.setattr(
        f"{__name__}._USERS",
        [*_USERS, {"id": 4, "nome": "Duda", "email": None, "imagem_url": None, "active": True}],
    )
    monkeypatch.setattr(f"{__name__}._USER_CARGOS", [*_USER_CARGOS, {"id_user": 4, "cargo": "seller"}])
    monkeypatch.setattr(f"{__name__}._CONTAS", [{"id": 1, "nome": "Jacob", "id_seller": 4}])
    cliente = _client(monkeypatch)
    monkeypatch.setattr(
        fontes_supabase_mod,
        "ler_metas",
        lambda: [{"id_user": 4, "cargo": "seller", "metrica": "numeros_captados", "valor_diario": 4}],
    )

    mes_linkedin = cliente.get("/funil/linkedin", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    mes_instagram = cliente.get("/funil/instagram", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    semana = cliente.get("/funil/linkedin", params={"granularidade": "semana", "periodo": "2026-W46"}).json()
    assert mes_linkedin["meta_numeros_captados"] == 250
    assert mes_instagram["meta_numeros_captados"] == 250
    assert semana["meta_numeros_captados"] == 20  # 4 × 5

    monkeypatch.setattr(f"{__name__}._CONTAS", [{"id": 1, "nome": "Jacob", "id_seller": None}])
    cache.invalidar()  # as contas do canal ficam em cache: sem isso, a 2ª leitura ainda vê o seller
    sem_seller_mes = cliente.get("/funil/linkedin", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    sem_seller_semana = cliente.get("/funil/linkedin", params={"granularidade": "semana", "periodo": "2026-W46"}).json()
    assert sem_seller_mes["meta_numeros_captados"] == 250
    assert sem_seller_semana["meta_numeros_captados"] is None


def _cenario_seller(monkeypatch, negocios):
    """Duda (4) dona das contas do LinkedIn e Lucas (13) do Instagram; PROSP_LINKEDIN=10, PROSP_INSTA=20."""
    from app.dominios.funil import rotas as funil_rotas_mod

    monkeypatch.setattr(
        f"{__name__}._USERS",
        [
            *_USERS,
            {"id": 4, "nome": "Duda", "email": None, "imagem_url": None, "active": True},
            {"id": 13, "nome": "Lucas", "email": None, "imagem_url": "l.png", "active": True},
        ],
    )
    monkeypatch.setattr(
        f"{__name__}._USER_CARGOS",
        [*_USER_CARGOS, {"id_user": 4, "cargo": "seller"}, {"id_user": 13, "cargo": "seller"}],
    )
    cliente = _client(monkeypatch)
    monkeypatch.setattr(
        fontes_supabase_mod,
        "ler_metas",
        lambda: [{"id_user": 13, "cargo": "seller", "metrica": "numeros_captados", "valor_diario": 3}],
    )
    contas = {
        "linkedin": [{"id": 4, "canal": "linkedin", "nome": "Jacob", "id_seller": 4}],
        "instagram": [{"id": 1, "canal": "instagram", "nome": "Mary", "id_seller": 13}],
    }
    monkeypatch.setattr(fontes_supabase_mod, "ler_contas_do_canal", lambda canal: contas[canal])
    monkeypatch.setattr(
        funil_seller_mod,
        "settings",
        dataclasses.replace(funil_seller_mod.settings, pipe_id_etiqueta_negocio_linkedin=10, pipe_id_etiqueta_negocio_instagram=20),
    )
    buscas = []

    def buscar(desde):
        buscas.append(desde)
        return negocios

    monkeypatch.setattr(funil_seller_mod, "buscar_negocios_criados", buscar)
    monkeypatch.setattr(funil_rotas_mod, "hoje_sp", lambda: date(2026, 11, 2))
    return cliente, buscas


def test_seller_200_com_numeros_captados_dos_negocios_criados_no_pipedrive_e_meta_por_seller(monkeypatch):
    negocios = [
        {"add_time": "2026-11-02T13:00:00Z", "label_ids": [20]},
        {"add_time": "2026-11-02T14:00:00Z", "label_ids": [20]},
        {"add_time": "2026-11-01T14:00:00Z", "label_ids": [20]},
        {"add_time": "2026-11-01T15:00:00Z", "label_ids": [10]},
        {"add_time": "2026-11-02T15:00:00Z", "label_ids": [99]},  # sem PROSP: não conta
        {"add_time": "2026-10-31T15:00:00Z", "label_ids": [10]},  # fora do período
    ]
    cliente, buscas = _cenario_seller(monkeypatch, negocios)

    resposta = cliente.get("/seller", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert buscas == [date(2020, 1, 1)]
    assert corpo["periodo"] == {"granularidade": "mes", "inicio": "2026-11-01", "fim": "2026-11-30"}
    assert corpo["avisos"] == []
    assert corpo["sellers"] == [
        {"id_user": "4", "nome": "Duda", "imagem_url": None, "numeros_captados": 1, "numeros_captados_hoje": 0, "meta": 250},
        {"id_user": "13", "nome": "Lucas", "imagem_url": "l.png", "numeros_captados": 3, "numeros_captados_hoje": 2, "meta": 250},
    ]


def test_seller_devolve_recordes_de_todo_o_historico(monkeypatch):
    negocios = [
        {"add_time": "2026-11-02T13:00:00Z", "label_ids": [20]},
        {"add_time": "2026-11-01T14:00:00Z", "label_ids": [20]},
        {"add_time": "2026-10-10T14:00:00Z", "label_ids": [10]},
        {"add_time": "2026-10-10T15:00:00Z", "label_ids": [10]},
        {"add_time": "2026-10-11T15:00:00Z", "label_ids": [10]},
    ]
    cliente, _ = _cenario_seller(monkeypatch, negocios)

    corpo = cliente.get("/seller", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    assert corpo["recordes"] == {
        "dia": {"id_user": "4", "valor": 2, "data": "2026-10-10"},
        "mes": {"id_user": "4", "valor": 3, "mes": "2026-10"},
    }


def test_seller_devolve_ote_100_da_env(monkeypatch):
    from app.dominios.funil import rotas as funil_rotas_mod

    cliente = _client(monkeypatch)
    monkeypatch.setattr(
        funil_rotas_mod, "settings", dataclasses.replace(funil_rotas_mod.settings, ote_100=2000.0)
    )
    resposta = cliente.get("/seller", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    assert resposta.json()["ote_100"] == 2000.0

    monkeypatch.setattr(
        funil_rotas_mod, "settings", dataclasses.replace(funil_rotas_mod.settings, ote_100=None)
    )
    cache.invalidar()
    corpo = cliente.get("/seller", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    assert corpo["ote_100"] is None


def test_seller_devolve_dias_uteis_com_hoje_inteiro_e_total_dias_mes(monkeypatch):
    """Previsão de fechamento do ranking: hoje conta como dia inteiro; mês inteiro tem DIAS_MES dias úteis."""
    from app import periodo as periodo_mod
    from app.dominios.funil import rotas as funil_rotas_mod

    cliente = _client(monkeypatch)
    monkeypatch.setattr(periodo_mod, "settings", dataclasses.replace(periodo_mod.settings, dias_mes=22))
    monkeypatch.setattr(funil_rotas_mod, "hoje_sp", lambda: date(2026, 12, 1))  # terça, 1º dia útil
    corpo = cliente.get("/seller", params={"granularidade": "mes", "periodo": "2026-12"}).json()
    assert corpo["dias_uteis"] == {"decorridos": 1, "total": 22}


def test_seller_periodo_invalido_400(monkeypatch):
    resposta = _client(monkeypatch).get("/seller", params={"granularidade": "mes", "periodo": "xx"})
    assert resposta.status_code == 400


def test_funil_com_pipedrive_fora_do_ar_avisa_e_zera(monkeypatch):
    cliente = _client(monkeypatch)
    monkeypatch.setattr(funil_pipedrive_mod, "buscar_pipedrive", _BUSCAR_PIPEDRIVE_REAL)

    def negocios_fora_do_ar(inicio):
        raise fonte_pipedrive_mod.PipedriveIndisponivel("fora")

    monkeypatch.setattr(fonte_pipedrive_mod, "negocios_criados_desde", negocios_fora_do_ar)

    # Falha não vai pro cache: a 2ª requisição tenta o Pipedrive de novo e avisa de novo.
    for _ in range(2):
        corpo = cliente.get("/funil/linkedin", params={"granularidade": "mes", "periodo": "2026-11"}).json()
        assert "fonte_indisponivel:pipedrive" in corpo["avisos"]
        assert corpo["sem_conta"]["numeros_captados"] == 0


def test_funil_instagram_abordagens_e_numeros_captados_vem_do_pipedrive_por_perfil(monkeypatch):
    cliente = _client(monkeypatch)
    monkeypatch.setattr(
        funil_pipedrive_mod,
        "buscar_pipedrive",
        lambda inicio, fim: DadosPipedrive(
            [
                Fato("abordagens", "instagram", 5, 901, "2026-11-02"),
                Fato("abordagens", "instagram", 5, 902, "2026-11-03"),
                Fato("numeros_captados", "instagram", 5, 901, "2026-11-02"),
                Fato("abordagens", "linkedin", 5, 901, "2026-11-02"),
            ],
            {901: (71,)},
        ),
    )
    monkeypatch.setenv("PIPE_ID_ETIQUETA_PESSOA_INSTAGRAM_JACOB", "71")

    corpo = cliente.get("/funil/instagram", params={"granularidade": "mes", "periodo": "2026-11"}).json()

    assert corpo["contas"][0]["metricas"]["abordagens"] == 1
    assert corpo["contas"][0]["metricas"]["numeros_captados"] == 1
    assert corpo["contas"][0]["metricas"]["conexoes_enviadas"] == 43  # planilha continua
    assert corpo["sem_conta"]["abordagens"] == 1
    assert corpo["sem_conta"]["numeros_captados"] == 0


def test_funil_canal_invalido_404(monkeypatch):
    resposta = _client(monkeypatch).get("/funil/tiktok", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 404
    assert resposta.json() == {"erro": {"codigo": "canal_invalido", "mensagem": "canal deve ser linkedin ou instagram"}}


def test_funil_sdr_200_com_sdrs_e_metricas_do_dashboard(monkeypatch):
    monkeypatch.setattr(f"{__name__}._USERS", [*_USERS, {"id": 14, "nome": "Juca", "email": None, "imagem_url": None, "active": True}])
    monkeypatch.setattr(f"{__name__}._USER_CARGOS", [*_USER_CARGOS, {"id_user": 14, "cargo": "sdr"}])
    client = _client(monkeypatch)
    monkeypatch.setattr(
        funil_pipedrive_mod,
        "buscar_pipedrive",
        lambda inicio, fim: DadosPipedrive(
            [
                Fato("numeros_captados", "linkedin", 1, 501, "2026-11-02"),
                Fato("numeros_captados", "linkedin", 1, 502, "2026-11-02"),
                Fato("numeros_captados", "instagram", 1, 503, "2026-11-02"),
                Fato("abordagens", "linkedin", 28932026, 504, "2026-11-03"),
                Fato("abordagens", "instagram", 28932026, 505, "2026-11-04"),
                Fato("respondidos", "linkedin", 28932026, 504, "2026-11-05"),
                Fato("indicacoes", None, 28932026, 506, "2026-11-05"),
                Fato("abordagens", "linkedin", 25564860, 507, "2026-11-03"),
            ],
            {501: (55,)},
            [FatoOrigem("abordados", "linkedin", "2026-11-03"), FatoOrigem("inscritos", "indicacao", "2026-11-06")],
        ),
    )
    monkeypatch.setenv("PIPE_ID_ETIQUETA_PESSOA_LINKEDIN_JACOB", "55")
    resposta = client.get("/funil-sdr", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert set(corpo) == {"periodo", "dias_uteis", "avisos", "metricas_time", "funis", "sdrs", "evento"}
    assert corpo["evento"] is None  # sem Confraria agendada
    # Geral = soma das 3 origens. Oportunidades = números captados LinkedIn (2, Pipedrive) + Instagram (0: a conta fake não tem seller) + indicações (1).
    # Inscritos: entradas no estágio Inscrito do Pipedrive no período, mesmo sem evento.
    assert corpo["funis"]["geral"] == {
        "numeros_captados": 2, "indicacoes": 1, "oportunidades": 3, "abordados": 1, "respondidos": 0, "inscritos": 1,
    }
    assert corpo["funis"]["indicacao"]["inscritos"] == 1
    assert corpo["funis"]["linkedin"]["oportunidades"] == 2
    assert corpo["funis"]["instagram"]["oportunidades"] == 0
    assert [(s["nome"], s["metricas"]["abordagens"], s["metricas"]["respondidos"], s["metricas"]["indicacoes"], s["metricas"]["inscricoes_realizadas"]) for s in corpo["sdrs"]] == [
        ("Nathan", 0, 0, 0, 3),
        ("Juca", 2, 1, 1, 0),
    ]
    indicacoes = next(m for m in corpo["metricas_time"] if m["metrica"] == "indicacoes")
    assert indicacoes["realizado"] == 1
    assert corpo["avisos"] == []


def test_funil_sdr_traz_a_proxima_confraria_para_o_velocimetro(monkeypatch):
    client = _client(monkeypatch)

    filtros_periodo: list[dict] = []

    def query_com_evento(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "e1", "title": "Confraria Akeel SP", "event_date": "2026-11-20T22:00:00", "capacity": 80}]
        if tabela == "registrations" and "created_at" in (filtros or {}).get("and", ""):
            filtros_periodo.append(filtros)
            return [{"id": "r1"}, {"id": "r2"}]
        if tabela == "registrations":
            return [{"event_id": "e1", "status": s} for s in ("pending", "pending", "approved", "rejected")]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_com_evento)
    corpo = client.get("/funil-sdr", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    assert corpo["evento"] == {
        "id": "e1", "titulo": "Confraria Akeel SP", "data": "2026-11-20T22:00:00",
        "inscritos": 4, "inscritos_periodo": 2, "aprovados": 1, "pendentes": 2, "rejeitados": 1,
        "capacidade": 80, "meta_velocimetro": 80,  # mês: a capacidade
    }
    # Inscritos do velocímetro: pendentes + aprovados + rejeitados, feitos no mês (meia-noite de SP em UTC).
    assert filtros_periodo == [{
        "event_id": "eq.e1",
        "status": "in.(approved,pending,rejected)",
        "and": '(created_at.gte."2026-11-01T03:00:00Z",created_at.lt."2026-12-01T03:00:00Z")',
    }]


def _contas_e_metricas_de_seller_fakes(monkeypatch, chamadas: list) -> None:
    """Contas do Instagram do seller 13 e números captados dele em `vw_metricas` (2 linhas no mesmo dia, uma por conta)."""
    monkeypatch.setattr(
        fontes_supabase_mod,
        "ler_contas_do_canal",
        lambda canal: [{"id": 1, "nome": "Jacob", "id_seller": 13}, {"id": 2, "nome": "Mary", "id_seller": 13}]
        if canal == "instagram"
        else [{"id": 1, "nome": "Alex", "id_seller": 4}],
    )

    def ler_metricas(cargo, ids, inicio, fim):
        chamadas.append((cargo, ids, inicio, fim))
        return [
            {"data": "2026-11-02", "id_user": 13, "metrica": "numeros_captados", "valor": 5},
            {"data": "2026-11-02", "id_user": 13, "metrica": "numeros_captados", "valor": 2},
            {"data": "2026-11-03", "id_user": 13, "metrica": "fups", "valor": 40},
            {"data": "2026-11-04", "id_user": 13, "metrica": "numeros_captados", "valor": None},
        ]

    monkeypatch.setattr(fontes_supabase_mod, "ler_metricas_do_cargo", ler_metricas)


def test_funil_sdr_instagram_captados_do_ranking_de_seller_e_inscritos_pelo_filtro_de_data_nao_pelo_evento(monkeypatch):
    client = _client(monkeypatch)
    chamadas: list = []
    _contas_e_metricas_de_seller_fakes(monkeypatch, chamadas)
    periodos_pedidos: list = []

    def pipedrive_fake(inicio, fim):
        periodos_pedidos.append((inicio, fim))
        return DadosPipedrive(
            [Fato("numeros_captados", "instagram", 1, 503, "2026-11-02")],
            {},
            [
                FatoOrigem("inscritos", "linkedin", "2026-11-10"),
                FatoOrigem("inscritos", "linkedin", "2026-11-11"),
                FatoOrigem("inscritos", "instagram", "2026-11-12"),
            ],
        )

    monkeypatch.setattr(funil_pipedrive_mod, "buscar_pipedrive", pipedrive_fake)

    def query_com_evento(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "e1", "title": "Imersão", "event_date": "2026-12-02T12:00:00", "capacity": 80}]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_com_evento)

    corpo = client.get("/funil-sdr", params={"granularidade": "mes", "periodo": "2026-11"}).json()

    # Mesma fonte do ranking de seller: vw_metricas do seller das contas do Instagram, no período.
    assert chamadas == [("seller", [13], date(2026, 11, 1), date(2026, 11, 30))]
    assert corpo["funis"]["instagram"]["numeros_captados"] == 7
    # Com evento agendado (02/12), os inscritos continuam sendo os do período filtrado (novembro), não os do evento.
    assert periodos_pedidos == [(date(2026, 11, 1), date(2026, 11, 30))]
    assert {o: corpo["funis"][o]["inscritos"] for o in ("geral", "linkedin", "instagram", "indicacao")} == {
        "geral": 3, "linkedin": 2, "instagram": 1, "indicacao": 0,
    }


def test_funil_instagram_total_de_numeros_captados_vem_do_ranking_de_seller(monkeypatch):
    cliente = _client(monkeypatch)
    chamadas: list = []
    _contas_e_metricas_de_seller_fakes(monkeypatch, chamadas)

    corpo = cliente.get("/funil/instagram", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    assert corpo["numeros_captados_total"] == 7
    assert chamadas == [("seller", [13], date(2026, 11, 1), date(2026, 11, 30))]

    # LinkedIn continua com o total pela soma das contas: sem total à parte.
    assert cliente.get("/funil/linkedin", params={"granularidade": "mes", "periodo": "2026-11"}).json()["numeros_captados_total"] is None


def test_funil_sdr_no_filtro_de_dia_meta_do_velocimetro_e_o_que_falta_dividido_pelos_dias_ate_o_evento(monkeypatch):
    from app.dominios.funil import rotas as funil_rotas_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(funil_rotas_mod, "hoje_sp", lambda: date(2026, 11, 23))
    filtros_hoje: list[dict] = []

    def query_com_evento(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            # 26/11 às 19h de SP: faltam 23, 24 e 25 = 3 dias.
            return [{"id": "e1", "title": "Imersão", "event_date": "2026-11-26T22:00:00", "capacity": 80}]
        if tabela == "registrations" and "created_at" in (filtros or {}).get("and", ""):
            filtros_hoje.append(filtros)
            return [{"id": "r1"}, {"id": "r2"}]  # 2 inscrições feitas hoje
        if tabela == "registrations":
            # 70 aprovados + 1 rejeitado agora = 71 inscritos; até ontem eram 69.
            return [{"event_id": "e1", "status": "approved"}] * 70 + [{"event_id": "e1", "status": "rejected"}]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_com_evento)
    corpo = client.get("/funil-sdr", params={"granularidade": "dia", "periodo": "2026-11-23"}).json()
    # Faltam 80 − 69 = 11 em 3 dias (seg 23 a qua 25): 11 / 3 arredondado para cima = 4 por dia (fixa no dia, as 2 de hoje não abatem).
    assert corpo["evento"]["meta_velocimetro"] == 4
    assert corpo["evento"]["inscritos_periodo"] == 2
    assert all('"2026-11-23T03:00:00Z"' in f["and"] for f in filtros_hoje)


def test_funil_sdr_na_semana_meta_do_velocimetro_e_a_diaria_vezes_6_limitada_ao_que_falta(monkeypatch):
    from app.dominios.funil import rotas as funil_rotas_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(funil_rotas_mod, "hoje_sp", lambda: date(2026, 11, 23))

    def query_com_evento(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            # 05/12: de seg 23/11 a sex 04/12 sem o domingo 29 = 11 dias.
            return [{"id": "e1", "title": "Imersão", "event_date": "2026-12-05T22:00:00", "capacity": 80}]
        if tabela == "registrations" and "created_at" in (filtros or {}).get("and", ""):
            return []
        if tabela == "registrations":
            return [{"event_id": "e1", "status": "approved"}] * 47
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_com_evento)
    corpo = client.get("/funil-sdr", params={"granularidade": "semana", "periodo": "2026-W48"}).json()
    # Faltam 33 em 11 dias = 3/dia → semana 18.
    assert corpo["evento"]["meta_velocimetro"] == 18


def test_funil_sdr_com_evento_escolhido_traz_os_numeros_dele(monkeypatch):
    client = _client(monkeypatch)
    filtros_eventos: list[dict] = []

    def query_com_evento(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            filtros_eventos.append(filtros)
            return [{"id": "e-antigo", "title": "Confraria Akeel RJ", "event_date": "2026-10-10T22:00:00", "capacity": 50}]
        if tabela == "registrations":
            return [{"event_id": "e-antigo", "status": s} for s in ("approved", "approved", "rejected")]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_com_evento)
    corpo = client.get("/funil-sdr", params={"granularidade": "mes", "periodo": "2026-11", "evento": "e-antigo"}).json()
    assert filtros_eventos[0]["and"] == '(id.eq."e-antigo")'
    assert (corpo["evento"]["id"], corpo["evento"]["aprovados"], corpo["evento"]["rejeitados"]) == ("e-antigo", 2, 1)


def test_funil_sdr_nao_busca_os_almocos_pagos(monkeypatch):
    client = _client(monkeypatch)
    chamadas: list = []

    def query_com_evento(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "e-antigo", "title": "Confraria Akeel RJ", "event_date": "2026-10-10T22:00:00", "capacity": 50}]
        if tabela == "registrations":
            return [{"event_id": "e-antigo", "status": s} for s in ("approved", "approved", "rejected")]
        return _fake_query(tabela, filtros, *a, **kw)

    def almocos_falso(data_evento):
        chamadas.append(data_evento)
        return 7

    monkeypatch.setattr(fontes_banco_mod, "query", query_com_evento)
    monkeypatch.setattr(funil_evento_mod, "buscar_almocos_pagos", almocos_falso)
    corpo = client.get("/funil-sdr", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    assert chamadas == []
    assert "almocos_pagos" not in corpo["evento"]


def test_funil_sdr_evento_com_caractere_invalido_400(monkeypatch):
    resposta = _client(monkeypatch).get(
        "/funil-sdr", params={"granularidade": "mes", "periodo": "2026-11", "evento": 'x",title.neq.y'}
    )
    assert resposta.status_code == 400


def test_sdr_200_com_ranking_previsao_e_serie_do_evento(monkeypatch):
    from app.dominios.funil import rotas as rotas_funil_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 11, 23))

    def query_pagina_sdr(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "e1", "title": "Imersão", "event_date": "2026-12-02T16:00:00+00:00", "capacity": 60}]
        if tabela == "registrations" and "order" in (filtros or {}):
            return [{"created_at": "2026-11-20T15:00:00+00:00"}]
        if tabela == "registrations":
            return []
        if tabela == "metricas_sdrs":
            return [{"id_user": 9, "data": "2026-11-03", "key_data_ref_user": "x", "ligacoes_realizadas": 4}]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_pagina_sdr)
    monkeypatch.setattr(
        fontes_supabase_mod, "ler_metas_do_cargo", lambda cargo: [{"id_user": 9, "metrica": "inscricoes_realizadas", "valor_diario": 4}]
    )
    resposta = client.get("/sdr", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["evento"] == {"id": "e1", "titulo": "Imersão", "data": "2026-12-02T16:00:00+00:00", "capacidade": 60}
    assert corpo["janela"] == {"inicio": "2026-11-20", "fim": "2026-12-01"}
    sdr = corpo["sdrs"][0]
    assert sdr["id_user"] == "9"
    assert sdr["inscricoes"] == 3
    assert sdr["ligacoes"] == 4
    assert sdr["pontuacao"] == 62
    assert sdr["posicao"] == 1
    assert len(sdr["serie_evento"]) == 10  # 20/11 a 01/12 sem os domingos 22 e 29
    # 3 da planilha (metricas_funil_sdr); meta = 4 × 20 (DIAS_MES: mês inteiro, 1º ao último dia).
    assert sdr["ranking_mes"] == {"inscricoes": 3, "inscricoes_hoje": 0, "meta": 80}
    assert corpo["mes_ranking"] == {"inicio": "2026-11-01", "fim": "2026-11-30"}
    assert corpo["janela_meta"] == {"inicio": "2026-11-01", "fim": "2026-11-30"}
    assert corpo["inscritos_sed_mes"] == 0  # o fake do SED não devolve inscrição no período


def test_sdr_devolve_ote_100_da_env(monkeypatch):
    from app.dominios.funil import rotas as rotas_funil_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 11, 23))
    monkeypatch.setattr(rotas_funil_mod, "settings", dataclasses.replace(rotas_funil_mod.settings, ote_100=2000.0))
    resposta = client.get("/sdr", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    assert resposta.json()["ote_100"] == 2000.0


def test_sdr_devolve_dias_uteis_com_hoje_inteiro_e_total_dias_mes(monkeypatch):
    from app import periodo as periodo_mod
    from app.dominios.funil import rotas as rotas_funil_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(periodo_mod, "settings", dataclasses.replace(periodo_mod.settings, dias_mes=22))
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 11, 23))  # segunda: 16 dias úteis até ela, contando ela inteira
    corpo = client.get("/sdr", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    assert corpo["dias_uteis"] == {"decorridos": 16, "total": 22}


def test_sdr_devolve_recordes_de_todo_o_historico(monkeypatch):
    from app.dominios.funil import rotas as rotas_funil_mod

    cliente = _client(monkeypatch)
    chamadas = []

    def query_espia(tabela, filtros=None, *a, **kw):
        chamadas.append((tabela, filtros))
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_espia)
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 11, 23))

    resposta = cliente.get("/sdr", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    # parâmetros do SQL: [início, fim]; recordes leem desde o início do histórico
    assert ("metricas_funil_sdr", [date(2020, 1, 1), date(2026, 11, 23)]) in chamadas
    assert resposta.json()["recordes"] == {
        "dia": {"id_user": "9", "valor": 3, "data": "2026-11-03"},
        "mes": {"id_user": "9", "valor": 3, "mes": "2026-11"},
    }


def test_sdr_nao_consulta_o_pipedrive_e_ranking_nao_tem_negocios(monkeypatch):
    from app.dominios.funil import rotas as rotas_funil_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 11, 23))

    def query_pagina_sdr(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "e1", "title": "Imersão", "event_date": "2026-12-02T16:00:00+00:00", "capacity": 60}]
        if tabela == "registrations" and "order" in (filtros or {}):
            return [{"created_at": "2026-11-20T15:00:00+00:00"}]
        if tabela == "registrations":
            return []
        if tabela == "metricas_sdrs":
            return [{"id_user": 9, "data": "2026-11-03", "key_data_ref_user": "x", "ligacoes_realizadas": 4}]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_pagina_sdr)

    def pipedrive_nao_deveria_ser_chamado(*args, **kwargs):
        raise AssertionError("Pipedrive não deveria ser chamado")

    monkeypatch.setattr(fonte_pipedrive_mod, "negocios_criados_desde", pipedrive_nao_deveria_ser_chamado)
    monkeypatch.setattr(
        fontes_supabase_mod, "ler_metas_do_cargo", lambda cargo: [{"id_user": 9, "metrica": "inscricoes_realizadas", "valor_diario": 4}]
    )
    resposta = client.get("/sdr", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert "negocios" not in corpo["sdrs"][0]["ranking_mes"]
    assert "fonte_indisponivel:pipedrive" not in corpo["avisos"]


def test_sdr_inscricoes_badge_e_meta_do_ranking_usam_o_mes_inteiro(monkeypatch):
    from app.dominios.funil import rotas as rotas_funil_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 11, 23))

    def query_pagina_sdr(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "e1", "title": "Imersão", "event_date": "2026-12-02T16:00:00+00:00", "capacity": 60}]
        if tabela == "registrations" and "order" in (filtros or {}):
            return [{"created_at": "2026-11-20T15:00:00+00:00"}]
        if tabela == "registrations":
            return []
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_pagina_sdr)
    monkeypatch.setattr(
        fontes_supabase_mod, "ler_metas_do_cargo", lambda cargo: [{"id_user": 9, "metrica": "inscricoes_realizadas", "valor_diario": 4}]
    )
    zeros = {m: 0 for m in rotas_funil_mod.sdr.METRICAS}
    intervalos = []

    def metricas_falsas(inicio, fim):
        intervalos.append((inicio, fim))
        linhas = [
            {**zeros, "id_user": 9, "data": "2026-11-03", "inscricoes_realizadas": 4},
            {**zeros, "id_user": 9, "data": "2026-11-28", "inscricoes_realizadas": 5},
            {**zeros, "id_user": 9, "data": "2026-12-01", "inscricoes_realizadas": 2},
        ]
        return [l for l in linhas if inicio.isoformat() <= l["data"] <= fim.isoformat()]

    monkeypatch.setattr(rotas_funil_mod.sdr, "buscar_metricas_funil_sdr", metricas_falsas)
    chamadas_sed = []

    def inscritos_falsos(id_evento, inicio, fim, status=("approved", "pending")):
        chamadas_sed.append((id_evento, inicio, fim, status))
        return 12

    monkeypatch.setattr(rotas_funil_mod, "contar_inscritos_no_periodo", inscritos_falsos)
    resposta = client.get("/sdr", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    # Mesmo com o evento em 02/12 e 1ª inscrição em 20/11, a janela é 01/11 a 30/11.
    assert corpo["janela_meta"] == {"inicio": "2026-11-01", "fim": "2026-11-30"}
    assert corpo["sdrs"][0]["ranking_mes"]["inscricoes"] == 9
    assert corpo["sdrs"][0]["ranking_mes"]["meta"] == 4 * 20  # meta = 4 × 20 (DIAS_MES: mês inteiro, 1º ao último dia)
    assert corpo["inscritos_sed_mes"] == 12
    assert chamadas_sed == [("e1", date(2026, 11, 1), date(2026, 11, 30), ("approved", "pending", "rejected"))]
    assert (date(2026, 11, 1), date(2026, 11, 30)) in intervalos


def test_sdr_ranking_segue_o_periodo_do_filtro(monkeypatch):
    from app.dominios.funil import rotas as rotas_funil_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 11, 25))

    def query_pagina_sdr(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "e1", "title": "Imersão", "event_date": "2026-12-02T16:00:00+00:00", "capacity": 60}]
        if tabela == "registrations" and "order" in (filtros or {}):
            return [{"created_at": "2026-11-20T15:00:00+00:00"}]
        if tabela == "registrations":
            return []
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_pagina_sdr)
    monkeypatch.setattr(
        fontes_supabase_mod, "ler_metas_do_cargo", lambda cargo: [{"id_user": 9, "metrica": "inscricoes_realizadas", "valor_diario": 4}]
    )
    zeros = {m: 0 for m in rotas_funil_mod.sdr.METRICAS}

    def metricas_falsas(inicio, fim):
        linhas = [
            {**zeros, "id_user": 9, "data": "2026-11-03", "inscricoes_realizadas": 4},
            {**zeros, "id_user": 9, "data": "2026-11-24", "inscricoes_realizadas": 5},
            {**zeros, "id_user": 9, "data": "2026-11-25", "inscricoes_realizadas": 2},
            {**zeros, "id_user": 9, "data": "2026-12-01", "inscricoes_realizadas": 3},
        ]
        return [l for l in linhas if inicio.isoformat() <= l["data"] <= fim.isoformat()]

    monkeypatch.setattr(rotas_funil_mod.sdr, "buscar_metricas_funil_sdr", metricas_falsas)
    chamadas_sed = []

    def inscritos_falsos(id_evento, inicio, fim, status=("approved", "pending")):
        chamadas_sed.append((id_evento, inicio, fim, status))
        return 12

    monkeypatch.setattr(rotas_funil_mod, "contar_inscritos_no_periodo", inscritos_falsos)
    resposta = client.get("/sdr", params={"granularidade": "semana", "periodo": "2026-W48"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["janela_meta"] == {"inicio": "2026-11-23", "fim": "2026-11-29"}
    assert corpo["mes_ranking"] == {"inicio": "2026-11-23", "fim": "2026-11-29"}
    assert corpo["sdrs"][0]["ranking_mes"] == {"inscricoes": 7, "inscricoes_hoje": 2, "meta": 20}
    assert corpo["inscritos_sed_mes"] == 12
    assert chamadas_sed == [("e1", date(2026, 11, 23), date(2026, 11, 29), ("approved", "pending", "rejected"))]


def test_sdr_meta_e_o_mes_inteiro_mesmo_com_evento_criado_no_meio_do_mes(monkeypatch):
    from app.dominios.funil import rotas as rotas_funil_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 11, 23))

    def query_sem_inscricao(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [
                {
                    "id": "e1",
                    "title": "Imersão",
                    "event_date": "2026-12-02T16:00:00+00:00",
                    "capacity": 60,
                    "created_at": "2026-11-10T14:00:00+00:00",
                }
            ]
        if tabela == "registrations":
            return []
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_sem_inscricao)
    monkeypatch.setattr(
        fontes_supabase_mod, "ler_metas_do_cargo", lambda cargo: [{"id_user": 9, "metrica": "inscricoes_realizadas", "valor_diario": 4}]
    )
    resposta = client.get("/sdr", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["janela_meta"] == {"inicio": "2026-11-01", "fim": "2026-11-30"}


def test_sdr_evento_com_caractere_invalido_400(monkeypatch):
    resposta = _client(monkeypatch).get(
        "/sdr", params={"granularidade": "mes", "periodo": "2026-11", "evento": "a;b"}
    )
    assert resposta.status_code == 400


def test_funil_sdr_eventos_lista_os_proximos_eventos(monkeypatch):
    client = _client(monkeypatch)

    def query_eventos(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "e1", "title": "Imersão Alta Cadência", "event_date": "2026-11-18T22:00:00"}]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_eventos)
    corpo = client.get("/funil-sdr/eventos").json()
    assert corpo["eventos"] == [{"id": "e1", "titulo": "Imersão Alta Cadência", "data": "2026-11-18T22:00:00"}]


def test_funil_evento_eventos_lista_as_imersoes(monkeypatch):
    client = _client(monkeypatch)
    filtros_eventos: list[dict] = []

    def query_imersoes(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            filtros_eventos.append(filtros)
            return [{"id": "i2", "title": "Imersão Alta Cadência", "event_date": "2026-12-02T16:00:00+00:00"}]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_imersoes)
    resposta = client.get("/funil-evento/eventos")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["eventos"] == [{"id": "i2", "titulo": "Imersão Alta Cadência", "data": "2026-12-02T16:00:00+00:00"}]
    assert corpo["avisos"] == []
    assert filtros_eventos[0]["title"] == "ilike.*imers*"


def test_funil_evento_sem_escolha_traz_a_proxima_imersao_com_o_retrato_de_agora(monkeypatch):
    client = _client(monkeypatch)
    chamadas_pipedrive: list[date] = []
    filtros_eventos: list[dict] = []

    def fake_pipedrive(data_evento):
        chamadas_pipedrive.append(data_evento)
        return {"inscritos": 5, "onboarding_agendado": 4, "onboarding_realizado": 3, "vendas": 1}

    def query_imersao(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            filtros_eventos.append(filtros)
            return [{"id": "i2", "title": "Imersão Alta Cadência", "event_date": "2026-12-02T16:00:00+00:00", "capacity": 60}]
        if tabela == "registrations" and "attended" in (filtros or {}):
            return [{"id": "r1"}, {"id": "r2"}]
        if tabela == "registrations":
            return [{"event_id": "i2", "status": s} for s in ("pending", "pending", "approved", "approved", "approved", "rejected")]
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(funil_evento_mod, "buscar_pipedrive_evento", fake_pipedrive)
    monkeypatch.setattr(funil_evento_mod, "buscar_almocos_pagos", lambda d: 0)
    monkeypatch.setattr(fontes_banco_mod, "query", query_imersao)
    resposta = client.get("/funil-evento", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["periodo"] == {"granularidade": "mes", "inicio": "2026-11-01", "fim": "2026-11-30"}
    assert corpo["avisos"] == []
    assert corpo["evento"] == {
        "id": "i2", "titulo": "Imersão Alta Cadência", "data": "2026-12-02T16:00:00+00:00",
        "total": 6, "aprovados": 3, "pendentes": 2, "rejeitados": 1, "almocos_pagos": 0,
    }
    assert corpo["funil"] == {
        "inscritos": 5, "onboarding_agendado": 4, "onboarding_realizado": 3, "comparecimento": 2, "vendas": 1,
    }
    assert chamadas_pipedrive == [date(2026, 12, 2)]
    assert filtros_eventos[0]["title"] == "ilike.*imers*"


def test_funil_evento_mostra_os_almocos_pagos_da_imersao(monkeypatch):
    client = _client(monkeypatch)
    datas: list[date] = []

    def query_imersao(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "i2", "title": "Imersão Alta Cadência", "event_date": "2026-12-02T16:00:00+00:00", "capacity": 60}]
        if tabela == "registrations":
            return []
        return _fake_query(tabela, filtros, *a, **kw)

    def almocos_falso(data_evento):
        datas.append(data_evento)
        return 7

    monkeypatch.setattr(funil_evento_mod, "buscar_pipedrive_evento", lambda _d: dict(funil_evento_mod.ZERADO))
    monkeypatch.setattr(funil_evento_mod, "buscar_almocos_pagos", almocos_falso)
    monkeypatch.setattr(fontes_banco_mod, "query", query_imersao)
    corpo = client.get("/funil-evento", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    assert corpo["evento"]["almocos_pagos"] == 7
    assert datas == [date(2026, 12, 2)]


def test_funil_evento_inscritos_vem_da_coluna_3_do_pipedrive_e_nao_do_sed(monkeypatch):
    client = _client(monkeypatch)

    def query_25_inscritos(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            return [{"id": "i3", "title": "Imersão", "event_date": "2026-12-02T16:00:00+00:00", "capacity": 60}]
        if tabela == "registrations" and "attended" in (filtros or {}):
            return []
        if tabela == "registrations":
            return [{"event_id": "i3", "status": "pending"}] * 15 + [{"event_id": "i3", "status": "approved"}] * 10
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(
        funil_evento_mod,
        "buscar_pipedrive_evento",
        lambda _d: {"inscritos": 7, "onboarding_agendado": 3, "onboarding_realizado": 2, "vendas": 0},
    )
    monkeypatch.setattr(fontes_banco_mod, "query", query_25_inscritos)
    corpo = client.get("/funil-evento", params={"granularidade": "mes", "periodo": "2026-11"}).json()
    assert corpo["funil"] == {
        "inscritos": 7, "onboarding_agendado": 3, "onboarding_realizado": 2, "comparecimento": 0, "vendas": 0,
    }
    assert corpo["evento"]["pendentes"] == 15
    assert corpo["evento"]["aprovados"] == 10


def test_funil_evento_com_evento_escolhido_usa_a_data_dele(monkeypatch):
    client = _client(monkeypatch)
    chamadas_pipedrive: list[date] = []
    filtros_eventos: list[dict] = []

    def fake_pipedrive(data_evento):
        chamadas_pipedrive.append(data_evento)
        return dict(funil_evento_mod.ZERADO)

    def query_com_evento(tabela, filtros=None, *a, **kw):
        if tabela == "events":
            filtros_eventos.append(filtros)
            return [{"id": "e-antigo", "title": "Imersão Alta Cadência", "event_date": "2026-11-17T12:00:00+00:00", "capacity": None}]
        if tabela == "registrations":
            return []
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(funil_evento_mod, "buscar_pipedrive_evento", fake_pipedrive)
    monkeypatch.setattr(fontes_banco_mod, "query", query_com_evento)
    resposta = client.get("/funil-evento", params={"granularidade": "semana", "periodo": "2026-W47", "evento": "e-antigo"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert filtros_eventos[0]["and"] == '(id.eq."e-antigo")'
    assert corpo["evento"]["id"] == "e-antigo"
    assert corpo["periodo"]["inicio"] == "2026-11-16"
    assert corpo["periodo"]["fim"] == "2026-11-22"
    assert chamadas_pipedrive == [date(2026, 11, 17)]


def test_funil_evento_sem_imersao_zera_o_funil(monkeypatch):
    client = _client(monkeypatch)
    chamadas_pipedrive: list[date] = []

    def fake_pipedrive(data_evento):
        chamadas_pipedrive.append(data_evento)
        return dict(funil_evento_mod.ZERADO)

    def query_sem_imersao(tabela, filtros=None, *a, **kw):
        if tabela in ("events", "registrations"):
            return []
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(funil_evento_mod, "buscar_pipedrive_evento", fake_pipedrive)
    monkeypatch.setattr(fontes_banco_mod, "query", query_sem_imersao)
    resposta = client.get("/funil-evento", params={"granularidade": "mes", "periodo": "2026-11"})
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["evento"] is None
    assert corpo["funil"] == {"inscritos": 0, "onboarding_agendado": 0, "onboarding_realizado": 0, "comparecimento": 0, "vendas": 0}
    assert chamadas_pipedrive == []


def test_funil_sdr_periodo_invalido_400(monkeypatch):
    resposta = _client(monkeypatch).get("/funil-sdr", params={"granularidade": "mes", "periodo": "xx"})
    assert resposta.status_code == 400


def test_funil_sdr_no_filtro_de_dia_busca_a_semana_ate_o_dia_para_o_grafico(monkeypatch):
    client = _client(monkeypatch)
    filtros_sdr: list = []

    def query_espia(tabela, filtros=None, *a, **kw):
        if tabela == "metricas_funil_sdr":
            filtros_sdr.append(filtros)
        return _fake_query(tabela, filtros, *a, **kw)

    monkeypatch.setattr(fontes_banco_mod, "query", query_espia)
    resposta = client.get("/funil-sdr", params={"granularidade": "dia", "periodo": "2026-11-16"})
    assert resposta.status_code == 200
    # parâmetros do SQL: [início, fim] = a semana até o dia
    assert filtros_sdr == [[date(2026, 11, 10), date(2026, 11, 16)]]


def test_no_stdout_so_saem_as_primeiras_leituras_com_horario_de_sp(monkeypatch):
    import logging
    import sys
    import time

    monkeypatch.setenv("TZ", "UTC")  # como o container do Easypanel
    time.tzset()

    import app.main  # noqa: F401  (configura o logging ao importar)

    log = logging.getLogger("app")
    assert log.getEffectiveLevel() == logging.INFO
    (handler,) = log.handlers
    assert handler.stream is sys.stdout
    registro = logging.LogRecord("app.workers", logging.INFO, "", 0, "Worker teste: primeira leitura ok", None, None)
    registro.created = 1795449600.0  # 2026-11-23 16:00:00 UTC
    try:
        linha = handler.format(registro)
    finally:
        monkeypatch.delenv("TZ")
        time.tzset()
    # horário de São Paulo (UTC-3), não o do container
    assert linha == "2026-11-23 13:00:00 INFO app.workers: Worker teste: primeira leitura ok"

    # no painel só sai o que vem marcado `no_painel` (as "primeiras leituras ok"); avisos e erros não
    registro.no_painel = True
    assert handler.filter(registro)
    aviso = logging.LogRecord("app.workers", logging.WARNING, "", 0, "Planilha sdrs: aba 'SDR3' pulada", None, None)
    assert not handler.filter(aviso)


def test_funil_evento_parametro_invalido_400(monkeypatch):
    client = _client(monkeypatch)
    evento_invalido = client.get(
        "/funil-evento", params={"granularidade": "mes", "periodo": "2026-11", "evento": 'x",title.neq.y'}
    )
    periodo_invalido = client.get("/funil-evento", params={"granularidade": "mes", "periodo": "xx"})
    assert evento_invalido.status_code == 400
    assert periodo_invalido.status_code == 400


def test_sdr_oportunidades_devolve_a_lista_de_hoje_e_o_relogio_do_servidor(monkeypatch):
    from app.dominios.funil import oportunidades as oportunidades_mod
    from app.dominios.funil import rotas as rotas_funil_mod

    client = _client(monkeypatch)
    monkeypatch.setattr(rotas_funil_mod, "hoje_sp", lambda: date(2026, 12, 18))
    dias = []
    linha = {"id": "1", "nome": "Ana", "telefone": "11 9", "origem": "linkedin", "criado_em": "2026-12-18T09:00:00-03:00"}

    def falsa(hoje):
        dias.append(hoje)
        return [linha]

    monkeypatch.setattr(oportunidades_mod, "buscar_oportunidades_do_dia", falsa)
    resposta = client.get("/sdr/oportunidades")
    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["oportunidades"] == [linha]
    assert corpo["avisos"] == []
    assert "agora" in corpo
    assert dias == [date(2026, 12, 18)]
