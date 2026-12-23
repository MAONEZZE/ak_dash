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
