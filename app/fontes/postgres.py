"""Postgres próprio do dash (DB_CONNECTION, schema DB_SCHEMA) via psycopg + pool. Leitura degrada para [] com aviso fonte_indisponivel:<tabela>; escrita levanta erro."""
from __future__ import annotations

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import settings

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
