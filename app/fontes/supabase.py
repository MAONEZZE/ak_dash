"""Leitura e escrita do Supabase principal (schema `NOME_SCHEMA`, hoje `dash_new`), uma função por dado. Leitura degrada para `[]` com aviso `fonte_indisponivel:<tabela>` (via `banco.query`); escrita levanta erro (workers)."""
from __future__ import annotations

from datetime import date, datetime

from psycopg import sql

from app.fontes import banco, postgres
from app.planilhas import COLUNAS_POR_TABELA


def ler_usuarios_ativos() -> list[dict]:
    return postgres.consultar("select * from users where active", tabela="users")


def ler_cargos_dos_usuarios() -> list[dict]:
    return postgres.consultar("select id_user, cargo from user_cargos", tabela="user_cargos")


def ler_metas() -> list[dict]:
    return postgres.consultar("select id_user, cargo, metrica, valor_diario from metas", tabela="metas")


def ler_metricas_do_cargo(cargo: str, ids: list[int], inicio: date, fim: date) -> list[dict]:
    return postgres.consultar(
        "select data, id_user, metrica, valor, conta from vw_metricas"
        " where id_user = any(%s) and data >= %s and data <= %s and cargo = %s",
        [ids, inicio, fim, cargo],
        tabela="vw_metricas",
    )


def ler_logs_do_periodo(inicio: date, fim: date) -> list[dict]:
    return postgres.consultar(
        "select data, hora, usuario_acao, atividade, cliente_nome from logs_pipedrive where data >= %s and data <= %s",
        [inicio, fim],
        tabela="logs_pipedrive",
    )


def ler_contas_do_canal(canal: str) -> list[dict]:
    return postgres.consultar(
        "select id, canal, nome, id_seller from contas_funil where canal = %s",
        [canal],
        tabela="contas_funil",
    )


def ler_metricas_das_contas(inicio: date, fim: date, ids: list[int] | None = None) -> list[dict]:
    filtro = "data >= %s and data <= %s"
    params = [inicio, fim]
    if ids is not None:
        filtro += " and id_conta = any(%s)"
        params.append(ids)
    colunas = ["id_conta", "data", *COLUNAS_POR_TABELA["metricas_contas"]]
    consulta = sql.SQL("select {} from metricas_contas where {}").format(
        sql.SQL(", ").join(sql.Identifier(c) for c in colunas),
        sql.SQL(filtro),
    )
    return postgres.consultar(consulta, params, tabela="metricas_contas")


def ler_metricas_funil_sdr(inicio: date, fim: date) -> list[dict]:
    colunas = ["id_user", "data", *COLUNAS_POR_TABELA["metricas_funil_sdr"]]
    consulta = sql.SQL("select {} from metricas_funil_sdr where data >= %s and data <= %s").format(
        sql.SQL(", ").join(sql.Identifier(c) for c in colunas),
    )
    return postgres.consultar(consulta, [inicio, fim], tabela="metricas_funil_sdr")


def ler_metas_funil_sdr() -> list[dict]:
    return postgres.consultar(
        "select metrica, periodo, id_user, valor from metas_funil_sdr",
        tabela="metas_funil_sdr",
    )


def ler_usuarios() -> list[dict]:
    return postgres.consultar("select id, nome from users", tabela="users")


def ler_ids_com_cargo(cargo: str) -> list[dict]:
    return postgres.consultar("select id_user from user_cargos where cargo = %s", [cargo], tabela="user_cargos")


def ler_metas_do_cargo(cargo: str) -> list[dict]:
    return postgres.consultar(
        "select id_user, metrica, valor_diario from metas where cargo = %s", [cargo], tabela="metas"
    )


def ler_metricas_planilha(tabela: str, inicio: date, fim: date, colunas: list[str]) -> list[dict]:
    consulta = sql.SQL("select id_user, data, key_data_ref_user, {cols} from {tabela} where data >= %s and data <= %s").format(
        cols=sql.SQL(", ").join(sql.Identifier(c) for c in colunas),
        tabela=sql.Identifier(tabela),
    )
    return postgres.consultar(consulta, [inicio, fim], tabela=tabela)


def gravar_metricas_planilha(tabela: str, linhas: list[dict]) -> None:
    postgres.upsert(tabela, linhas, on_conflict="key_data_ref_user")


def gravar_metas(linhas: list[dict]) -> None:
    postgres.upsert("metas", linhas, on_conflict="id_user,cargo,metrica")


def apagar_meta(id_user: int, cargo: str, metrica: str) -> None:
    postgres.executar(
        "delete from metas where id_user = %s and cargo = %s and metrica = %s",
        [id_user, cargo, metrica],
    )


def gravar_metricas_funil_sdr(linhas: list[dict]) -> None:
    postgres.upsert("metricas_funil_sdr", linhas, on_conflict="id_user,data")


def gravar_metas_funil_sdr(linhas: list[dict]) -> None:
    postgres.upsert("metas_funil_sdr", linhas, on_conflict="metrica,periodo,id_user")


def apagar_meta_funil_sdr(metrica: str, periodo: str, id_user: int | None) -> None:
    postgres.executar(
        "delete from metas_funil_sdr where metrica = %s and periodo = %s and id_user is not distinct from %s",
        [metrica, periodo, id_user],
    )


def gravar_metricas_contas(linhas: list[dict]) -> None:
    postgres.upsert("metricas_contas", linhas, on_conflict="id_conta,data")


def gravar_contas_funil(linhas: list[dict]) -> None:
    postgres.upsert("contas_funil", linhas, on_conflict="canal,nome")


def ler_notas_financeiro_dos_meses(meses: list[str]) -> list[dict]:
    return postgres.consultar(
        "select * from notas_financeiro where mes = any(%s::date[])",
        [meses],
        tabela="notas_financeiro",
    )


def ler_notas_financeiro_do_periodo(inicio: date, fim: date) -> list[dict]:
    return postgres.consultar(
        "select * from notas_financeiro where (mes >= %s and mes <= %s) or (data_referencia >= %s and data_referencia <= %s)",
        [inicio.replace(day=1), fim, inicio, fim],
        tabela="notas_financeiro",
    )


def gravar_notas_financeiro(linhas: list[dict]) -> None:
    postgres.upsert("notas_financeiro", linhas, on_conflict="chave")


def apagar_notas_financeiro(mes: str, linhas: list[int]) -> None:
    postgres.executar(
        "delete from notas_financeiro where mes = %s and linha = any(%s)",
        [mes, linhas],
    )


def ler_logs(colunas: str) -> list[dict]:
    consulta = sql.SQL("select {} from logs_pipedrive").format(
        sql.SQL(", ").join(sql.Identifier(c.strip()) for c in colunas.split(","))
    )
    return postgres.consultar(consulta, tabela="logs_pipedrive")


def gravar_logs(linhas: list[dict]) -> None:
    postgres.upsert("logs_pipedrive", linhas, on_conflict="chave")


def apagar_logs(chaves: list[str]) -> None:
    postgres.executar("delete from logs_pipedrive where chave = any(%s)", [chaves])


def ler_negocios_pipedrive() -> list[dict]:
    return postgres.consultar(
        "select id_deal, id_dono, id_pessoa, stage_change_time from pipedrive_negocios",
        tabela="pipedrive_negocios",
    )


def gravar_negocios_pipedrive(linhas: list[dict]) -> None:
    banco.upsert("pipedrive_negocios", linhas, on_conflict="id_deal")


def gravar_entradas_estagio(linhas: list[dict]) -> None:
    banco.upsert("pipedrive_entradas_estagio", linhas, on_conflict="id_deal,id_estagio")


def ler_entradas_estagio(ids_estagio: list[int], desde: datetime, ate: datetime) -> list[dict]:
    """Entradas nos estágios com `desde <= entrou_em < ate`, com o dono e a pessoa atuais do negócio."""
    return postgres.consultar(
        "select id_deal, id_estagio, entrou_em, id_dono, id_pessoa from vw_pipedrive_entradas_estagio"
        " where id_estagio = any(%s) and entrou_em >= %s and entrou_em < %s",
        [ids_estagio, desde, ate],
        tabela="vw_pipedrive_entradas_estagio",
    )
