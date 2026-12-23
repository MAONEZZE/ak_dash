from app.fontes import postgres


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
