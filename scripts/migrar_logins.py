"""Copia email e hash de auth.users do Supabase de origem (DATABASE_URL) para usuarios_login do Postgres novo.

Uso (a partir de ak_dash/):
    DB_SCHEMA=public .venv/bin/python -m scripts.migrar_logins
"""
from __future__ import annotations

import os

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

from app.fontes import login, postgres


def logins_validos(registros: list[dict]) -> list[tuple[str, str]]:
    return [
        (registro["email"].lower(), registro["encrypted_password"])
        for registro in registros
        if registro["email"] and registro["encrypted_password"]
    ]


def main() -> int:
    load_dotenv()
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        raise SystemExit("DATABASE_URL não configurada no ak_dash/.env")

    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        registros = conn.execute("select email, encrypted_password from auth.users").fetchall()

    pares = logins_validos(registros)
    for email, senha_hash in pares:
        login.gravar_usuario(email, senha_hash)
    print(f"migrados: {len(pares)}")
    return 0


if __name__ == "__main__":
    try:
        codigo = main()
    finally:
        postgres.fechar_pool()  # sem isso o pool fica com a thread aberta e avisa na saída
    raise SystemExit(codigo)
