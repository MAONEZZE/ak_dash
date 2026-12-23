from datetime import date

from app.fontes import supabase


def test_leituras_de_pessoas_cargos_e_metas(banco_teste):
    banco_teste("cargos", [{"cargo": "sdr"}, {"cargo": "seller"}])
    banco_teste(
        "users",
        [
            {"id": 1, "nome": "Juca", "active": True},
            {"id": 2, "nome": "Ana", "active": False},
        ],
    )
    banco_teste("user_cargos", [{"id_user": 1, "cargo": "sdr"}, {"id_user": 2, "cargo": "seller"}])
    banco_teste(
        "metas",
        [
            {"id_user": 1, "cargo": "sdr", "metrica": "abordagens", "valor_diario": 10},
            {"id_user": 2, "cargo": "seller", "metrica": "fups", "valor_diario": 3},
        ],
    )

    assert [l["id"] for l in supabase.ler_usuarios_ativos()] == [1]
    assert sorted(supabase.ler_cargos_dos_usuarios(), key=lambda l: l["id_user"]) == [
        {"id_user": 1, "cargo": "sdr"},
        {"id_user": 2, "cargo": "seller"},
    ]

    metas = sorted(supabase.ler_metas(), key=lambda l: l["id_user"])
    assert [{k: m[k] for k in ("id_user", "cargo", "metrica", "valor_diario")} for m in metas] == [
        {"id_user": 1, "cargo": "sdr", "metrica": "abordagens", "valor_diario": 10},
        {"id_user": 2, "cargo": "seller", "metrica": "fups", "valor_diario": 3},
    ]

    usuarios = sorted(supabase.ler_usuarios(), key=lambda l: l["id"])
    assert usuarios == [{"id": 1, "nome": "Juca"}, {"id": 2, "nome": "Ana"}]

    assert supabase.ler_ids_com_cargo("sdr") == [{"id_user": 1}]
    assert supabase.ler_metas_do_cargo("seller") == [{"id_user": 2, "metrica": "fups", "valor_diario": 3}]


def test_ler_metricas_do_cargo_filtra_cargo_pessoas_e_periodo(banco_teste):
    banco_teste("cargos", [{"cargo": "sdr"}])
    banco_teste(
        "users",
        [
            {"id": 9, "nome": "Ana"},
            {"id": 14, "nome": "Bia"},
            {"id": 20, "nome": "Carla"},
        ],
    )
    banco_teste(
        "user_cargos",
        [{"id_user": 9, "cargo": "sdr"}, {"id_user": 14, "cargo": "sdr"}, {"id_user": 20, "cargo": "sdr"}],
    )
    banco_teste(
        "metricas_sdrs",
        [
            {"id_user": 9, "data": "2026-10-31", "key_data_ref_user": "9-2026-10-31", "ligacoes_efetuadas": 1},
            {"id_user": 9, "data": "2026-11-01", "key_data_ref_user": "9-2026-11-01", "ligacoes_efetuadas": 2, "indicacoes": 3},
            {"id_user": 14, "data": "2026-11-30", "key_data_ref_user": "14-2026-11-30", "reunioes_agendadas": 4},
            {"id_user": 20, "data": "2026-11-15", "key_data_ref_user": "20-2026-11-15", "ligacoes_efetuadas": 5},
        ],
    )

    linhas = supabase.ler_metricas_do_cargo("sdr", [9, 14], date(2026, 11, 1), date(2026, 11, 30))

    assert all(set(l) == {"data", "id_user", "metrica", "valor", "conta"} for l in linhas)
    assert sorted(linhas, key=lambda l: (l["data"], l["id_user"], l["metrica"])) == [
        {"data": "2026-11-01", "id_user": 9, "metrica": "indicacoes", "valor": 3, "conta": None},
        {"data": "2026-11-01", "id_user": 9, "metrica": "ligacoes_efetuadas", "valor": 2, "conta": None},
        {"data": "2026-11-30", "id_user": 14, "metrica": "reunioes_agendadas", "valor": 4, "conta": None},
    ]


def test_leituras_dos_logs(banco_teste):
    banco_teste("users", [{"id": 1, "nome": "Juca", "active": True}])
    banco_teste(
        "logs_pipedrive",
        [
            {"chave": "k1", "id_user": 1, "data": "2026-10-31", "hora": "09:00:00", "usuario_acao": "Juca", "atividade": "Indicações", "cliente_nome": "Ana", "ocorrencias": 1},
            {"chave": "k2", "id_user": 1, "data": "2026-11-01", "hora": "10:00:00", "usuario_acao": "Juca", "atividade": "Indicações", "cliente_nome": "Bia", "ocorrencias": 1},
            {"chave": "k3", "id_user": 1, "data": "2026-11-30", "hora": "11:00:00", "usuario_acao": "Juca", "atividade": "Reuniões", "cliente_nome": "Carla", "ocorrencias": 1},
        ],
    )

    periodo = sorted(supabase.ler_logs_do_periodo(date(2026, 11, 1), date(2026, 11, 30)), key=lambda l: l["data"])
    assert periodo == [
        {"data": "2026-11-01", "hora": "10:00:00", "usuario_acao": "Juca", "atividade": "Indicações", "cliente_nome": "Bia"},
        {"data": "2026-11-30", "hora": "11:00:00", "usuario_acao": "Juca", "atividade": "Reuniões", "cliente_nome": "Carla"},
    ]

    todos = supabase.ler_logs("chave,id_user")
    assert len(todos) == 3
    assert all(set(l) == {"chave", "id_user"} for l in todos)
