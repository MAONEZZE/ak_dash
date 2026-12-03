"""Guarda de conformidade com `docs/contract/openapi.yaml`: os paths e os

campos obrigatórios do contrato batem com o que o BFF de fato expõe. Não é
um golden-file byte-exato (isso já causou o drift documentado no histórico
do projeto) — é uma checagem estrutural que pega o caso mais comum: alguém
muda a resposta e esquece do contrato, ou vice-versa.
"""
from __future__ import annotations

import os

import yaml

from app.main import app

CONTRATO_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "docs", "contract", "openapi.yaml"
)


def _carregar_openapi() -> dict:
    with open(CONTRATO_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def test_openapi_e_yaml_valido():
    spec = _carregar_openapi()
    assert spec["openapi"].startswith("3.")


def test_todos_os_paths_do_contrato_existem_no_bff():
    spec = _carregar_openapi()
    rotas_bff = set(app.openapi()["paths"])
    for caminho in spec["paths"]:
        assert caminho in rotas_bff, f"path '{caminho}' está no contrato mas não no BFF"


def test_bff_nao_expoe_rota_de_dado_ausente_do_contrato():
    spec = _carregar_openapi()
    caminhos_contrato = set(spec["paths"])
    rotas_publicas = set(app.openapi()["paths"]) - {"/saude"}
    faltando = rotas_publicas - caminhos_contrato
    assert faltando == set(), f"rota(s) exposta(s) pelo BFF e ausente(s) do contrato: {faltando}"


def test_schema_respostacargo_tem_os_campos_que_o_bff_produz():
    spec = _carregar_openapi()
    campos = set(spec["components"]["schemas"]["RespostaComercial"]["required"])
    assert campos == {"periodo", "periodo_parcial", "dias_uteis", "avisos", "pessoas", "serie_diaria", "metricas_time"}


def test_schema_metricatime_e_metrica_tem_os_indicadores():
    schemas = _carregar_openapi()["components"]["schemas"]
    assert set(schemas["MetricaTime"]["required"]) == {
        "metrica",
        "nome_exibicao",
        "meta_periodo",
        "realizado",
        "pct_atingimento",
        "falta_folga",
        "horas_restantes",
        "media_necessaria",
        "previsao",
    }
    indicadores = {"pct_atingimento", "falta_folga", "horas_restantes", "media_necessaria", "previsao"}
    assert indicadores <= set(schemas["Metrica"]["required"])
    assert set(schemas["FaltaFolga"]["required"]) == {"tipo", "valor"}
    assert set(schemas["MediaNecessaria"]["required"]) == {"valor", "unidade", "situacao"}


def test_schema_respostageral_tem_os_campos_que_o_bff_produz():
    spec = _carregar_openapi()
    campos = set(spec["components"]["schemas"]["RespostaGeral"]["required"])
    assert campos == {"periodo", "dias_uteis", "cards", "eventos", "logs", "pessoas", "avisos"}


def test_schema_respostafunil_tem_os_campos_que_o_bff_produz():
    schemas = _carregar_openapi()["components"]["schemas"]
    assert set(schemas["RespostaFunil"]["required"]) == {
        "periodo", "avisos", "contas", "meta_numeros_captados", "sem_conta", "numeros_captados_total",
    }
    assert "DashboardFunil" not in schemas
    assert set(schemas["ContaFunil"]["required"]) == {"id_conta", "nome", "metricas", "serie"}
    assert set(schemas["DiaContaFunil"]["required"]) == {"data", "metricas"}
    assert schemas["ContaFunil"]["properties"]["serie"]["items"]["$ref"] == "#/components/schemas/DiaContaFunil"
    assert set(schemas["ContaFunil"]["properties"]["metricas"]["required"]) == {
        "conexoes_enviadas",
        "conexoes_aceitas",
        "mensagens_abordagem",
        "abordagens",
        "follows_abordagem",
        "respondidos",
        "in_mails",
        "fups",
        "numeros_captados",
        "indicacoes",
    }


def test_schema_respostafinanceiro_tem_os_campos_que_o_bff_produz():
    spec = _carregar_openapi()
    campos = set(spec["components"]["schemas"]["RespostaFinanceiro"]["required"])
    assert campos == {"periodo", "notas"}


def test_notafinanceiro_tem_os_campos_que_o_bff_produz():
    schemas = _carregar_openapi()["components"]["schemas"]
    assert set(schemas["NotaFinanceiro"]["required"]) == {
        "chave",
        "mes",
        "data_referencia",
        "cliente",
        "categoria",
        "produto",
        "valor_pago",
        "valor_venda",
        "forma_pagamento",
        "canal",
    }
    assert schemas["RespostaFinanceiro"]["properties"]["notas"]["items"]["$ref"] == "#/components/schemas/NotaFinanceiro"


def test_pessoa_aceita_tres_cargos_e_email_opcional():
    spec = _carregar_openapi()
    pessoa = spec["components"]["schemas"]["Pessoa"]
    assert set(pessoa["properties"]["cargo"]["enum"]) == {"seller", "sdr", "closer"}
    assert "email" not in pessoa["required"]
    assert pessoa["properties"]["email"]["nullable"] is True
