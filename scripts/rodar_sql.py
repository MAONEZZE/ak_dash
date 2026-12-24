"""Roda um arquivo .sql (numa transação) ou uma consulta avulsa no Postgres de DB_CONNECTION."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv


def main(argv: list[str]) -> int:
    load_dotenv()
    dsn = os.environ.get("DB_CONNECTION")
    if not dsn:
        raise SystemExit("DB_CONNECTION não configurada no ak_dash/.env")

    parser = argparse.ArgumentParser(description=__doc__)
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("arquivo", nargs="?", help="arquivo .sql a rodar numa transação")
    grupo.add_argument("-c", "--consulta", help="consulta SQL avulsa")
    parser.add_argument("--schema", help="schema do search_path (ex.: teste)")
    args = parser.parse_args(argv)
    opcoes = {"options": f"-c search_path={args.schema}"} if args.schema else {}

    if args.arquivo is not None:
        sql = Path(args.arquivo).read_text(encoding="utf-8")
        with psycopg.connect(dsn, **opcoes) as conn:
            conn.execute(sql)
        print(f"ok: {args.arquivo}")
    else:
        with psycopg.connect(dsn, **opcoes) as conn:
            with conn.cursor() as cur:
                cur.execute(args.consulta)
                if cur.description is not None:
                    for linha in cur.fetchall():
                        print("\t".join(str(valor) for valor in linha))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
