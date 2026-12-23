import pytest
import psycopg

from app.fontes import banco, postgres


def test_consultar_devolve_linhas_no_formato_do_postgrest(banco_teste):
    banco_teste("users", [{"id": 1, "nome": "Juca", "active": True}])
    banco_teste(
        "logs_pipedrive",
        [
            {
                "chave": "k1",
                "id_user": 1,
                "data": "2026-11-25",
                "hora": "13:45:00",
                "atividade": "x",
                "ocorrencias": 1,
            }
        ],
    )

    linhas = postgres.consultar(
        "select data, hora, criado_em from logs_pipedrive where chave = %s",
        ["k1"],
        tabela="logs_pipedrive",
    )

    assert len(linhas) == 1
    assert linhas[0]["data"] == "2026-11-25"
    assert linhas[0]["hora"] == "13:45:00"
    assert isinstance(linhas[0]["criado_em"], str)

    assert postgres.consultar("select nome from users", [], tabela="users") == [{"nome": "Juca"}]


def test_consultar_com_erro_devolve_vazio_e_avisa_a_tabela(banco_teste):
    banco.iniciar_registro_de_falhas()
    antes = banco.falhas_na_thread()

    linhas = postgres.consultar("select * from tabela_que_nao_existe", [], tabela="tabela_que_nao_existe")

    assert linhas == []
    assert banco.falhas_na_thread() == antes + 1
    assert banco.tabelas_com_falha() == ["tabela_que_nao_existe"]


def test_executar_grava_devolve_returning_e_levanta_erro(banco_teste):
    linhas = postgres.executar("insert into cargos (cargo) values (%s) returning cargo", ["sdr"])

    assert linhas == [{"cargo": "sdr"}]
    assert postgres.consultar("select cargo from cargos", [], tabela="cargos") == [{"cargo": "sdr"}]

    with pytest.raises(psycopg.Error):
        postgres.executar("insert into tabela_que_nao_existe values (1)", [])


def test_upsert_insere_e_atualiza_pelo_conflito(banco_teste):
    banco_teste("users", [{"id": 1, "nome": "Juca", "active": True}])
    banco_teste("cargos", [{"cargo": "sdr"}])
    banco_teste("user_cargos", [{"id_user": 1, "cargo": "sdr"}])
    banco_teste("metas", [{"id_user": 1, "cargo": "sdr", "metrica": "abordagens", "valor_diario": 10}])

    postgres.upsert(
        "metas",
        [
            {"id_user": 1, "cargo": "sdr", "metrica": "abordagens", "valor_diario": 20},
            {"id_user": 1, "cargo": "sdr", "metrica": "fups", "valor_diario": 5},
        ],
        on_conflict="id_user,cargo,metrica",
    )

    linhas = postgres.consultar("select metrica, valor_diario from metas order by metrica", [], tabela="metas")
    assert [(linha["metrica"], float(linha["valor_diario"])) for linha in linhas] == [
        ("abordagens", 20.0),
        ("fups", 5.0),
    ]

    postgres.upsert("metas", [], on_conflict="id_user,cargo,metrica")

    assert postgres.consultar("select metrica, valor_diario from metas order by metrica", [], tabela="metas") == linhas


def test_erro_de_conexao_isolado_tenta_de_novo_e_devolve_o_dado(monkeypatch):
    chamadas = []

    def falso(sql, params):
        chamadas.append(sql)
        if len(chamadas) == 1:
            raise psycopg.OperationalError("caiu")
        return [{"id": 1}]

    monkeypatch.setattr(postgres, "_executar_uma_vez", falso)

    assert postgres.consultar("select 1", [], tabela="users") == [{"id": 1}]
    assert len(chamadas) == 2

    def sempre_cai(sql, params):
        raise psycopg.OperationalError("caiu")

    banco.iniciar_registro_de_falhas()
    monkeypatch.setattr(postgres, "_executar_uma_vez", sempre_cai)

    assert postgres.consultar("select 1", [], tabela="users") == []
