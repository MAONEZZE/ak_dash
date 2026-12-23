from datetime import UTC, date, datetime

from app.fontes import postgres, supabase
from app.planilhas import COLUNAS_POR_TABELA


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


def test_escritas_do_worker_base(banco_teste):
    banco_teste("cargos", [{"cargo": "sdr"}])
    banco_teste("users", [{"id": 9, "nome": "Ana", "active": True}])
    banco_teste("user_cargos", [{"id_user": 9, "cargo": "sdr"}])
    banco_teste(
        "metas",
        [
            {"id_user": 9, "cargo": "sdr", "metrica": "abordagens", "valor_diario": 10},
            {"id_user": 9, "cargo": "sdr", "metrica": "fups", "valor_diario": 2},
        ],
    )

    linha = {"id_user": 9, "data": "2026-11-05", "key_data_ref_user": "2026-11-05_9", "ligacoes_efetuadas": 1}
    supabase.gravar_metricas_planilha("metricas_sdrs", [linha])
    supabase.gravar_metricas_planilha("metricas_sdrs", [{**linha, "ligacoes_efetuadas": 3}])
    supabase.gravar_metas([{"id_user": 9, "cargo": "sdr", "metrica": "abordagens", "valor_diario": 12}])
    supabase.apagar_meta(9, "sdr", "fups")

    metricas = postgres.consultar("select key_data_ref_user, ligacoes_efetuadas from metricas_sdrs", tabela="metricas_sdrs")
    assert metricas == [{"key_data_ref_user": "2026-11-05_9", "ligacoes_efetuadas": 3}]

    metas = postgres.consultar("select metrica, valor_diario from metas", tabela="metas")
    assert metas == [{"metrica": "abordagens", "valor_diario": 12}]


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


def test_leituras_dos_funis(banco_teste):
    banco_teste("cargos", [{"cargo": "sdr"}, {"cargo": "seller"}])
    banco_teste(
        "users",
        [
            {"id": 1, "nome": "Juca", "active": True},
            {"id": 2, "nome": "Ana", "active": True},
        ],
    )
    banco_teste("user_cargos", [{"id_user": 1, "cargo": "sdr"}, {"id_user": 2, "cargo": "seller"}])
    banco_teste(
        "contas_funil",
        [
            {"id": 1, "canal": "linkedin", "nome": "Jacob", "id_seller": 2},
            {"id": 2, "canal": "linkedin", "nome": "Mariana", "id_seller": 2},
            {"id": 3, "canal": "instagram", "nome": "Mary", "id_seller": None},
        ],
    )
    banco_teste(
        "metricas_contas",
        [
            {"id_conta": 1, "data": "2026-11-05", "abordagens": 4},
            {"id_conta": 2, "data": "2026-11-05", "abordagens": 6},
            {"id_conta": 3, "data": "2026-11-05", "abordagens": 8},
            {"id_conta": 1, "data": "2026-12-01", "abordagens": 9},
        ],
    )
    banco_teste(
        "metricas_funil_sdr",
        [
            {"id_user": 1, "data": "2026-11-10", "abordagens": 12},
            {"id_user": 1, "data": "2026-11-20", "abordagens": 7},
        ],
    )
    banco_teste(
        "metas_funil_sdr",
        [
            {"metrica": "abordagens", "periodo": "dia", "id_user": 1, "valor": 10},
            {"metrica": "abordagens", "periodo": "semana", "id_user": None, "valor": 50},
        ],
    )

    contas = sorted(supabase.ler_contas_do_canal("linkedin"), key=lambda l: l["id"])
    assert [l["id"] for l in contas] == [1, 2]
    assert all(set(l) == {"id", "canal", "nome", "id_seller"} for l in contas)

    com_ids = supabase.ler_metricas_das_contas(date(2026, 11, 1), date(2026, 11, 30), ids=[1, 2])
    assert sorted(l["id_conta"] for l in com_ids) == [1, 2]
    assert all(set(l) == {"id_conta", "data"} | set(COLUNAS_POR_TABELA["metricas_contas"]) for l in com_ids)

    sem_ids = supabase.ler_metricas_das_contas(date(2026, 11, 1), date(2026, 11, 30))
    assert len(sem_ids) == 3

    funil = supabase.ler_metricas_funil_sdr(date(2026, 11, 10), date(2026, 11, 16))
    assert len(funil) == 1
    assert funil[0]["data"] == "2026-11-10"
    assert set(funil[0]) == {"id_user", "data"} | set(COLUNAS_POR_TABELA["metricas_funil_sdr"])

    metas = supabase.ler_metas_funil_sdr()
    assert len(metas) == 2
    assert all(set(m) == {"metrica", "periodo", "id_user", "valor"} for m in metas)
    assert any(m["id_user"] is None for m in metas)


def test_ler_metricas_planilha_traz_colunas_pedidas_no_periodo(banco_teste):
    banco_teste("users", [{"id": 1, "nome": "Juca", "active": True}])
    banco_teste(
        "metricas_sellers",
        [
            {"id_user": 1, "data": "2026-09-30", "key_data_ref_user": "1-2026-09-30", "fups": 1, "numeros_captados": 1},
            {"id_user": 1, "data": "2026-10-15", "key_data_ref_user": "1-2026-10-15", "fups": 4, "numeros_captados": 7},
        ],
    )

    linhas = supabase.ler_metricas_planilha("metricas_sellers", date(2026, 10, 1), date(2026, 10, 31), ["fups", "numeros_captados"])

    assert linhas == [
        {"id_user": 1, "data": "2026-10-15", "key_data_ref_user": "1-2026-10-15", "fups": 4, "numeros_captados": 7},
    ]


def test_leituras_das_notas_do_financeiro(banco_teste):
    def nota(chave, mes, data_referencia, linha):
        return {
            "chave": chave,
            "mes": mes,
            "linha": linha,
            "data_referencia": data_referencia,
            "forma_pagamento": "PIX",
        }

    banco_teste(
        "notas_financeiro",
        [
            nota("2026-07:2", "2026-07-01", "2026-08-25", 2),
            nota("2026-10:2", "2026-10-01", "2026-10-05", 2),
            nota("2026-11:2", "2026-11-01", "2026-07-01", 2),
            nota("2027-01:2", "2027-01-01", "2027-01-05", 2),
        ],
    )

    dos_meses = supabase.ler_notas_financeiro_dos_meses(["2026-10-01", "2026-11-01"])
    assert sorted(l["chave"] for l in dos_meses) == ["2026-10:2", "2026-11:2"]
    assert all(
        set(l) == {
            "chave", "mes", "linha", "cliente", "categoria", "produto", "valor_pago", "valor_venda",
            "data_venda", "data_referencia", "forma_pagamento", "canal", "vendedor", "id_vendedor",
            "status", "atualizado_em",
        }
        for l in dos_meses
    )

    do_periodo = supabase.ler_notas_financeiro_do_periodo(date(2026, 8, 20), date(2026, 12, 31))
    assert sorted(l["chave"] for l in do_periodo) == ["2026-07:2", "2026-10:2", "2026-11:2"]


def test_leituras_do_pipedrive(banco_teste):
    banco_teste(
        "pipedrive_negocios",
        [
            {"id_deal": 100, "id_dono": 7, "id_pessoa": 70},
            {"id_deal": 101},
        ],
    )
    banco_teste(
        "pipedrive_entradas_estagio",
        [
            {"id_deal": 100, "id_estagio": 5, "entrou_em": "2026-11-25T12:00:00+00:00"},
            {"id_deal": 100, "id_estagio": 6, "entrou_em": "2026-11-25T13:00:00+00:00"},
            {"id_deal": 101, "id_estagio": 5, "entrou_em": "2026-11-26T00:00:00+00:00"},
        ],
    )

    negocios = supabase.ler_negocios_pipedrive()
    assert len(negocios) == 2
    assert all(set(l) == {"id_deal", "id_dono", "id_pessoa", "stage_change_time"} for l in negocios)

    entradas = supabase.ler_entradas_estagio([5], datetime(2026, 11, 25, tzinfo=UTC), datetime(2026, 11, 26, tzinfo=UTC))
    assert [(l["id_deal"], l["id_estagio"]) for l in entradas] == [(100, 5)]
    assert set(entradas[0]) == {"id_deal", "id_estagio", "entrou_em", "id_dono", "id_pessoa"}
    assert entradas[0]["entrou_em"] == "2026-11-25T12:00:00+00:00"
    assert entradas[0]["id_dono"] == 7


def test_escritas_do_pipedrive(banco_teste):
    supabase.gravar_negocios_pipedrive([{"id_deal": 100, "id_dono": 7, "id_pessoa": 70}])
    supabase.gravar_negocios_pipedrive([{"id_deal": 100, "id_dono": 8, "id_pessoa": 70}])
    supabase.gravar_entradas_estagio([{"id_deal": 100, "id_estagio": 5, "entrou_em": "2026-11-25T12:00:00+00:00"}])
    supabase.gravar_entradas_estagio([{"id_deal": 100, "id_estagio": 5, "entrou_em": "2026-11-25T12:00:00+00:00"}])

    negocios = postgres.consultar("select id_deal, id_dono from pipedrive_negocios", tabela="pipedrive_negocios")
    assert negocios == [{"id_deal": 100, "id_dono": 8}]

    entradas = postgres.consultar(
        "select id_deal, id_estagio from pipedrive_entradas_estagio", tabela="pipedrive_entradas_estagio"
    )
    assert entradas == [{"id_deal": 100, "id_estagio": 5}]


def test_escritas_do_funil_sdr(banco_teste):
    banco_teste("users", [{"id": 9, "nome": "Ana", "active": True}])
    banco_teste(
        "metas_funil_sdr",
        [
            {"metrica": "abordagens", "periodo": "dia", "id_user": 9, "valor": 10},
            {"metrica": "abordagens", "periodo": "semana", "id_user": None, "valor": 50},
            {"metrica": "fups", "periodo": "semana", "id_user": None, "valor": 5},
        ],
    )

    supabase.gravar_metricas_funil_sdr([{"id_user": 9, "data": "2026-11-10", "abordagens": 3}])
    supabase.gravar_metricas_funil_sdr([{"id_user": 9, "data": "2026-11-10", "abordagens": 8}])
    supabase.gravar_metas_funil_sdr([{"metrica": "abordagens", "periodo": "dia", "id_user": 9, "valor": 12}])
    supabase.apagar_meta_funil_sdr("abordagens", "semana", None)

    funil = postgres.consultar("select id_user, data, abordagens from metricas_funil_sdr", tabela="metricas_funil_sdr")
    assert funil == [{"id_user": 9, "data": "2026-11-10", "abordagens": 8}]

    metas = postgres.consultar("select metrica, periodo, id_user, valor from metas_funil_sdr", tabela="metas_funil_sdr")
    assert sorted(metas, key=lambda m: (m["metrica"], m["periodo"])) == [
        {"metrica": "abordagens", "periodo": "dia", "id_user": 9, "valor": 12},
        {"metrica": "fups", "periodo": "semana", "id_user": None, "valor": 5},
    ]


def test_escritas_das_contas_dos_funis(banco_teste):
    banco_teste("users", [{"id": 1, "nome": "Juca", "active": True}])

    supabase.gravar_contas_funil([{"canal": "linkedin", "nome": "Jacob", "id_seller": 1}])
    supabase.gravar_contas_funil([{"canal": "linkedin", "nome": "Jacob", "id_seller": 1}])
    id_conta = postgres.consultar("select id from contas_funil", tabela="contas_funil")[0]["id"]

    coluna = COLUNAS_POR_TABELA["metricas_contas"][0]
    supabase.gravar_metricas_contas([{"id_conta": id_conta, "data": "2026-11-05", coluna: 3}])
    supabase.gravar_metricas_contas([{"id_conta": id_conta, "data": "2026-11-05", coluna: 4}])

    contas = postgres.consultar("select canal, nome, id_seller from contas_funil", tabela="contas_funil")
    assert contas == [{"canal": "linkedin", "nome": "Jacob", "id_seller": 1}]

    metricas = postgres.consultar(f"select {coluna} from metricas_contas", tabela="metricas_contas")
    assert metricas == [{coluna: 4}]


def test_escritas_das_notas_do_financeiro(banco_teste):
    def nota(linha, valor_pago):
        return {
            "chave": f"2026-11:{linha}",
            "mes": "2026-11-01",
            "linha": linha,
            "data_referencia": "2026-11-05",
            "forma_pagamento": "PIX",
            "valor_pago": valor_pago,
        }

    supabase.gravar_notas_financeiro([nota(5, 100.0), nota(6, 200.0), nota(7, 300.0)])
    supabase.gravar_notas_financeiro([nota(6, 250.0)])
    supabase.apagar_notas_financeiro("2026-11-01", [5, 7])

    notas = postgres.consultar("select linha, valor_pago from notas_financeiro", tabela="notas_financeiro")
    assert notas == [{"linha": 6, "valor_pago": 250.0}]


def test_escritas_dos_logs(banco_teste):
    banco_teste("users", [{"id": 1, "nome": "Juca", "active": True}])

    def log(chave, ocorrencias=1):
        return {
            "chave": chave,
            "id_user": 1,
            "data": "2026-11-01",
            "hora": "10:00:00",
            "usuario_acao": "Juca",
            "atividade": "Indicações",
            "cliente_nome": "Bia",
            "ocorrencias": ocorrencias,
        }

    supabase.gravar_logs([log("k1"), log("k2"), log("k3")])
    supabase.gravar_logs([log("k2", ocorrencias=2)])
    supabase.apagar_logs(["k1", "k3"])

    logs = postgres.consultar("select chave, ocorrencias from logs_pipedrive", tabela="logs_pipedrive")
    assert logs == [{"chave": "k2", "ocorrencias": 2}]
