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


def divergencias(origem: dict[str, int], destino: dict[str, int]) -> list[str]:
    linhas = []
    for tabela in sorted(origem):
        if tabela not in destino:
            linhas.append(f"{tabela}: origem {origem[tabela]}, destino ausente")
        elif destino[tabela] != origem[tabela]:
            linhas.append(f"{tabela}: origem {origem[tabela]}, destino {destino[tabela]}")
    return linhas
