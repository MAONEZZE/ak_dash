import scripts.migrar_supabase as migrar
from scripts.migrar_supabase import comandos_mover_schema


def test_comandos_movem_tabelas_antes_das_views_e_apagam_o_schema_de_origem():
    comandos = comandos_mover_schema(
        ["users", "metas"], ["vw_metricas"], origem="dash_new", destino="teste"
    )

    assert comandos == [
        'CREATE SCHEMA IF NOT EXISTS "teste"',
        'ALTER TABLE "dash_new"."users" SET SCHEMA "teste"',
        'ALTER TABLE "dash_new"."metas" SET SCHEMA "teste"',
        'ALTER VIEW "dash_new"."vw_metricas" SET SCHEMA "teste"',
        'DROP SCHEMA "dash_new"',
    ]


def test_divergencias_listam_tabela_faltando_e_contagem_diferente():
    origem = {"users": 11, "metas": 27, "logs_pipedrive": 1058}
    destino = {"users": 11, "metas": 26}

    assert migrar.divergencias(origem, destino) == [
        "logs_pipedrive: origem 1058, destino ausente",
        "metas: origem 27, destino 26",
    ]
    assert migrar.divergencias(origem, dict(origem)) == []
