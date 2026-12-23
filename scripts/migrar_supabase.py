"""Copia o schema dash_new do Supabase (DATABASE_URL) para o schema de destino do Postgres novo (DB_CONNECTION) com pg_dump/psql e confere as contagens."""
from __future__ import annotations


def comandos_mover_schema(
    tabelas: list[str], views: list[str], origem: str, destino: str
) -> list[str]:
    comandos = [f'CREATE SCHEMA IF NOT EXISTS "{destino}"']
    comandos += [f'ALTER TABLE "{origem}"."{t}" SET SCHEMA "{destino}"' for t in tabelas]
    comandos += [f'ALTER VIEW "{origem}"."{v}" SET SCHEMA "{destino}"' for v in views]
    comandos.append(f'DROP SCHEMA "{origem}"')
    return comandos
