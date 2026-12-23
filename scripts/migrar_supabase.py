"""Copia o schema dash_new do Supabase (DATABASE_URL) para o schema de destino do Postgres novo (DB_CONNECTION) com pg_dump/psql e confere as contagens."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

import psycopg
from psycopg import sql
from dotenv import load_dotenv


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


def main(argv: list[str]) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", required=True, choices=["teste", "public"])
    parser.add_argument("--sem-dados", action="store_true", help="copia só a estrutura, sem os dados")
    args = parser.parse_args(argv)
    schema = args.destino
    sem_dados = args.sem_dados

    dsn_origem = os.environ.get("DATABASE_URL")
    if not dsn_origem:
        raise SystemExit("DATABASE_URL não configurada no ak_dash/.env")
    dsn_destino = os.environ.get("DB_CONNECTION")
    if not dsn_destino:
        raise SystemExit("DB_CONNECTION não configurada no ak_dash/.env")

    pg_dump = shutil.which("pg_dump") or "/opt/homebrew/opt/libpq/bin/pg_dump"
    psql = shutil.which("psql") or "/opt/homebrew/opt/libpq/bin/psql"

    with psycopg.connect(dsn_destino) as conn:
        tabelas_no_schema = conn.execute(
            "select count(*) from information_schema.tables where table_schema=%s", (schema,)
        ).fetchone()[0]
        dash_new_existe = conn.execute(
            "select count(*) from information_schema.schemata where schema_name=%s", ("dash_new",)
        ).fetchone()[0]
    if tabelas_no_schema:
        raise SystemExit(f"destino já tem tabelas no schema {schema}")
    if dash_new_existe:
        raise SystemExit("destino já tem o schema dash_new")

    diretorio = tempfile.mkdtemp()
    caminho = os.path.join(diretorio, "dash_new.sql")
    try:
        try:
            subprocess.run(
                [
                    pg_dump,
                    f"--dbname={dsn_origem}",
                    "--schema=dash_new",
                    "--no-owner",
                    "--no-privileges",
                    "--no-publications",
                    "--no-subscriptions",
                    *(["--schema-only"] if sem_dados else []),
                    "-f",
                    caminho,
                ],
                check=True,
            )
        except subprocess.CalledProcessError as erro:
            raise SystemExit(f"pg_dump falhou (código {erro.returncode})") from None

        try:
            subprocess.run(
                [psql, f"--dbname={dsn_destino}", "-v", "ON_ERROR_STOP=1", "--single-transaction", "-f", caminho],
                check=True,
            )
        except subprocess.CalledProcessError as erro:
            raise SystemExit(f"psql falhou (código {erro.returncode})") from None

        with psycopg.connect(dsn_destino) as conn:
            tabelas = [
                linha[0]
                for linha in conn.execute(
                    "select table_name from information_schema.tables "
                    "where table_schema=%s and table_type='BASE TABLE'",
                    ("dash_new",),
                ).fetchall()
            ]
            views = [
                linha[0]
                for linha in conn.execute(
                    "select table_name from information_schema.tables "
                    "where table_schema=%s and table_type='VIEW'",
                    ("dash_new",),
                ).fetchall()
            ]
            for comando in comandos_mover_schema(tabelas, views, origem="dash_new", destino=schema):
                conn.execute(comando)

        if not sem_dados:
            with psycopg.connect(dsn_origem) as conn:
                tabelas_origem = [
                    linha[0]
                    for linha in conn.execute(
                        "select table_name from information_schema.tables "
                        "where table_schema=%s and table_type='BASE TABLE'",
                        ("dash_new",),
                    ).fetchall()
                ]
                contagens_origem = {
                    t: conn.execute(
                        sql.SQL("select count(*) from {}.{}").format(
                            sql.Identifier("dash_new"), sql.Identifier(t)
                        )
                    ).fetchone()[0]
                    for t in tabelas_origem
                }

            with psycopg.connect(dsn_destino) as conn:
                tabelas_destino = [
                    linha[0]
                    for linha in conn.execute(
                        "select table_name from information_schema.tables "
                        "where table_schema=%s and table_type='BASE TABLE'",
                        (schema,),
                    ).fetchall()
                ]
                contagens_destino = {
                    t: conn.execute(
                        sql.SQL("select count(*) from {}.{}").format(
                            sql.Identifier(schema), sql.Identifier(t)
                        )
                    ).fetchone()[0]
                    for t in tabelas_destino
                }

            linhas = divergencias(contagens_origem, contagens_destino)
            if linhas:
                for linha in linhas:
                    print(linha)
                return 1

        print(f"ok: dash_new → {schema}")
        return 0
    finally:
        shutil.rmtree(diretorio, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
