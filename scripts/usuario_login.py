"""Gerencia o login próprio: cria usuário, troca a senha ou remove o acesso.

Exemplos:
    .venv/bin/python -m scripts.usuario_login criar pessoa@akeel.com.br --senha s3nha
    .venv/bin/python -m scripts.usuario_login trocar-senha pessoa@akeel.com.br
    .venv/bin/python -m scripts.usuario_login remover pessoa@akeel.com.br

Sem --senha, a senha é pedida em silêncio (getpass).
"""
from __future__ import annotations

import argparse
import getpass
import sys

import bcrypt
from dotenv import load_dotenv

from app.fontes import login, postgres


def _hash(senha: str) -> str:
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt(10)).decode()


def main(argv: list[str]) -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    subcomandos = parser.add_subparsers(dest="comando", required=True)
    for nome in ("criar", "trocar-senha"):
        sub = subcomandos.add_parser(nome)
        sub.add_argument("email")
        sub.add_argument("--senha")
    remover = subcomandos.add_parser("remover")
    remover.add_argument("email")
    args = parser.parse_args(argv)

    if args.comando == "remover":
        if login.remover_usuario(args.email):
            print(f"removido: {args.email}")
            return 0
        print(f"não encontrado: {args.email}")
        return 1

    senha = args.senha if args.senha is not None else getpass.getpass("Senha: ")
    login.gravar_usuario(args.email, _hash(senha))
    return 0


if __name__ == "__main__":
    try:
        codigo = main(sys.argv[1:])
    finally:
        postgres.fechar_pool()  # sem isso o pool fica com a thread aberta e avisa na saída
    raise SystemExit(codigo)
