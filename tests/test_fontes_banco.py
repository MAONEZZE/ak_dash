import httpx
import pytest

from app import cache
from app.fontes import banco


def _query(tabela):
    return banco.query(tabela, schema="dash_teste", url_base="https://exemplo.supabase.co", service_key="chave")


@pytest.fixture(autouse=True)
def _cache_limpo():
    cache.invalidar()
    yield
    cache.invalidar()


def _resposta(linhas):
    return httpx.Response(200, json=linhas, request=httpx.Request("GET", "https://exemplo.supabase.co"))


def test_timeout_isolado_tenta_de_novo_e_devolve_o_dado(monkeypatch):
    respostas = [httpx.ReadTimeout("lento"), _resposta([{"id": 1}])]

    def _get(*a, **k):
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(banco._cliente, "get", _get)
    assert _query("metricas_metas") == [{"id": 1}]


def test_timeout_persistente_degrada_para_vazio(monkeypatch):
    def _get(*a, **k):
        raise httpx.ReadTimeout("lento")

    monkeypatch.setattr(banco._cliente, "get", _get)
    assert _query("metricas_metas") == []


def test_resultado_de_consulta_que_falhou_nao_fica_no_cache(monkeypatch):
    fora_do_ar = True

    def _get(*a, **k):
        if fora_do_ar:
            raise httpx.ReadTimeout("lento")
        return _resposta([{"id": 1}])

    monkeypatch.setattr(banco._cliente, "get", _get)
    assert cache.obter_ou_calcular("metas", 60, lambda: _query("metricas_metas")) == []

    fora_do_ar = False
    assert cache.obter_ou_calcular("metas", 60, lambda: _query("metricas_metas")) == [{"id": 1}]


def test_resultado_de_consulta_bem_sucedida_fica_no_cache(monkeypatch):
    chamadas = []

    def _get(*a, **k):
        chamadas.append(1)
        return _resposta([{"id": 1}])

    monkeypatch.setattr(banco._cliente, "get", _get)
    cache.obter_ou_calcular("metas", 60, lambda: _query("metricas_metas"))
    cache.obter_ou_calcular("metas", 60, lambda: _query("metricas_metas"))
    assert len(chamadas) == 1


def test_schema_vai_no_accept_profile(monkeypatch):
    headers_recebidos = []

    def _get(*a, **k):
        headers_recebidos.append(k["headers"])
        return _resposta([])

    monkeypatch.setattr(banco._cliente, "get", _get)
    _query("users")
    assert headers_recebidos[-1]["Accept-Profile"] == "dash_teste"

    banco.query("events", schema="SED", url_base="https://exemplo.supabase.co", service_key="chave")
    assert headers_recebidos[-1]["Accept-Profile"] == "SED"


def test_tabela_que_falhou_fica_registrada_pra_virar_aviso(monkeypatch):
    def _get(*a, **k):
        return httpx.Response(404, json={"code": "PGRST205"}, request=httpx.Request("GET", "https://exemplo.supabase.co"))

    monkeypatch.setattr(banco._cliente, "get", _get)
    banco.iniciar_registro_de_falhas()
    assert _query("vw_metricas") == []
    assert _query("vw_metricas") == []
    assert banco.tabelas_com_falha() == ["vw_metricas"]

    banco.iniciar_registro_de_falhas()
    assert banco.tabelas_com_falha() == []


def test_em_paralelo_devolve_na_ordem_e_traz_as_falhas_das_threads(monkeypatch):
    def _get(url, *a, **k):
        if url.endswith("/quebrada"):
            raise httpx.ConnectError("fora")
        return _resposta([{"t": url.rsplit("/", 1)[1]}])

    monkeypatch.setattr(banco._cliente, "get", _get)
    banco.iniciar_registro_de_falhas()
    antes = banco.falhas_na_thread()

    resultado = banco.em_paralelo(lambda: _query("a"), lambda: _query("quebrada"), lambda: _query("b"))

    assert resultado == [[{"t": "a"}], [], [{"t": "b"}]]
    assert banco.tabelas_com_falha() == ["quebrada"]
    assert banco.falhas_na_thread() == antes + 1
