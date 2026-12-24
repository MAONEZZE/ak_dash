"""Postgres próprio do dash (DB_CONNECTION, schema DB_SCHEMA) via psycopg + pool. Leitura degrada para [] com aviso fonte_indisponivel:<tabela>; escrita levanta erro."""
from __future__ import annotations

import logging
import threading
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Sequence

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings
from app.fontes import banco

logger = logging.getLogger(__name__)

_pool: ConnectionPool | None = None
# Os workers sobem juntos no boot e pedem o pool ao mesmo tempo: sem a trava, cada
# thread abria o seu e os excedentes eram descartados com conexões abertas.
_trava_pool = threading.Lock()


def _obter_pool() -> ConnectionPool:
    global _pool
    if _pool is not None:
        return _pool
    with _trava_pool:
        if _pool is not None:
            return _pool
        if not settings.db_connection:
            raise RuntimeError("DB_CONNECTION não configurada")
        _pool = ConnectionPool(
            conninfo=settings.db_connection,
            min_size=1,
            max_size=10,
            open=True,
            check=ConnectionPool.check_connection,
            kwargs={
                "options": f"-c search_path={settings.db_schema} -c timezone=UTC",
                "row_factory": dict_row,
                "autocommit": True,
            },
        )
    return _pool


def fechar_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
    _pool = None


def _para_json(valor: Any) -> Any:
    if isinstance(valor, (datetime, date, time)):
        return valor.isoformat()
    if isinstance(valor, Decimal):
        return float(valor)
    return valor


_TENTATIVAS = 2


def _executar_uma_vez(sql: str | sql.Composable, params: Sequence[Any]) -> list[dict]:
    with _obter_pool().connection() as conn:
        cur = conn.execute(sql, params)
        if cur.description is None:
            return []
        linhas = cur.fetchall()
    return [{coluna: _para_json(valor) for coluna, valor in linha.items()} for linha in linhas]


def _com_nova_tentativa(sql: str | sql.Composable, params: Sequence[Any]) -> list[dict]:
    for tentativa in range(1, _TENTATIVAS + 1):
        try:
            return _executar_uma_vez(sql, params)
        except psycopg.OperationalError:
            if tentativa == _TENTATIVAS:
                raise
            logger.info("Consulta Postgres falhou na tentativa %d — tentando de novo", tentativa)
    raise AssertionError("inalcançável")


def consultar(sql: str | sql.Composable, params: Sequence[Any] = (), *, tabela: str) -> list[dict]:
    try:
        return _com_nova_tentativa(sql, params)
    except (psycopg.Error, RuntimeError):
        logger.warning("Consulta Postgres à tabela '%s' falhou — degradando para vazio", tabela, exc_info=True)
        banco.registrar_falha(tabela)
        return []


def executar(sql: str, params: Sequence[Any] = ()) -> list[dict]:
    return _com_nova_tentativa(sql, params)


def upsert(tabela: str, linhas: list[dict], on_conflict: str) -> None:
    """Insere as linhas; quando a chave de `on_conflict` já existe, atualiza as demais colunas. Erro sobe."""
    if not linhas:
        return
    colunas = list(linhas[0])
    conflito = on_conflict.split(",")
    atualizar = [coluna for coluna in colunas if coluna not in conflito]
    if atualizar:
        acao = sql.SQL("DO UPDATE SET {}").format(
            sql.SQL(", ").join(sql.SQL("{0} = EXCLUDED.{0}").format(sql.Identifier(coluna)) for coluna in atualizar)
        )
    else:
        acao = sql.SQL("DO NOTHING")
    comando = sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT ({}) {}").format(
        sql.Identifier(tabela),
        sql.SQL(", ").join(sql.Identifier(coluna) for coluna in colunas),
        sql.SQL(", ").join(sql.Placeholder() for _ in colunas),
        sql.SQL(", ").join(sql.Identifier(coluna) for coluna in conflito),
        acao,
    )
    parametros = [[linha[coluna] for coluna in colunas] for linha in linhas]
    for tentativa in range(1, _TENTATIVAS + 1):
        try:
            with _obter_pool().connection() as conn:
                with conn.transaction():
                    conn.cursor().executemany(comando, parametros)
            return
        except psycopg.OperationalError:
            if tentativa == _TENTATIVAS:
                raise
            logger.info("Escrita Postgres na tabela '%s' falhou na tentativa %d — tentando de novo", tabela, tentativa)
    raise AssertionError("inalcançável")
