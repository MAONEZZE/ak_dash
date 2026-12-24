"""Configuração comum da suíte.

DIAS_MES fixo em 20 antes de qualquer import de `app`: `app/config.py` chama `load_dotenv()`, que não
sobrescreve env já definida, e sem isso o DIAS_MES do `.env` local (ex.: 22) vazava para os testes de metas.
"""
import os

os.environ["DIAS_MES"] = "20"

import dataclasses  # noqa: E402

import pytest  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from psycopg import sql  # noqa: E402

from app import config  # noqa: E402
from app.fontes import postgres  # noqa: E402


@pytest.fixture
def banco_teste(monkeypatch):
    """Postgres real no schema `teste`, com as tabelas zeradas. Pula se não houver DB_CONNECTION.

    Entrega `inserir(tabela, linhas)` para preparar dados. Só trunca tabelas de `teste`.
    """
    load_dotenv()
    conexao = os.getenv("DB_CONNECTION")
    if not conexao:
        pytest.skip("DB_CONNECTION ausente")

    monkeypatch.setattr(
        postgres,
        "settings",
        dataclasses.replace(config.settings, db_connection=conexao, db_schema="teste"),
    )
    postgres.fechar_pool()
    assert postgres.settings.db_schema == "teste"

    with postgres._obter_pool().connection() as conn:
        tabelas = [
            linha["table_name"]
            for linha in conn.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'teste' AND table_type = 'BASE TABLE'"
            )
        ]
        if tabelas:
            conn.execute(
                sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(
                    sql.SQL(", ").join(sql.Identifier("teste", tabela) for tabela in tabelas)
                )
            )

    def inserir(tabela: str, linhas: list[dict]) -> None:
        with postgres._obter_pool().connection() as conn:
            for linha in linhas:
                colunas = list(linha)
                conn.execute(
                    sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                        sql.Identifier("teste", tabela),
                        sql.SQL(", ").join(sql.Identifier(coluna) for coluna in colunas),
                        sql.SQL(", ").join(sql.Placeholder() for _ in colunas),
                    ),
                    [linha[coluna] for coluna in colunas],
                )

    yield inserir

    postgres.fechar_pool()
