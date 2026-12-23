"""Postgres próprio do dash (DB_CONNECTION, schema DB_SCHEMA) via psycopg + pool. Leitura degrada para [] com aviso fonte_indisponivel:<tabela>; escrita levanta erro."""
from __future__ import annotations

import logging
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Sequence

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings
from app.fontes import banco

logger = logging.getLogger(__name__)

_pool: ConnectionPool | None = None


def _obter_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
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


def consultar(sql: str, params: Sequence[Any] = (), *, tabela: str) -> list[dict]:
    try:
        with _obter_pool().connection() as conn:
            linhas = conn.execute(sql, params).fetchall()
    except (psycopg.Error, RuntimeError):
        logger.warning("Consulta Postgres à tabela '%s' falhou — degradando para vazio", tabela, exc_info=True)
        banco.registrar_falha(tabela)
        return []
    return [{coluna: _para_json(valor) for coluna, valor in linha.items()} for linha in linhas]
