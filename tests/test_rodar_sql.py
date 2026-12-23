from __future__ import annotations

import pytest

from scripts import rodar_sql


def test_sem_database_url_aborta_com_mensagem(monkeypatch):
    monkeypatch.delenv("DB_CONNECTION", raising=False)
    monkeypatch.setattr(rodar_sql, "load_dotenv", lambda *a, **k: None)

    with pytest.raises(SystemExit) as exc:
        rodar_sql.main(["-c", "select 1"])

    assert str(exc.value) == "DB_CONNECTION não configurada no ak_dash/.env"


def test_schema_vira_search_path_da_conexao(monkeypatch):
    monkeypatch.setenv("DB_CONNECTION", "postgresql://x")
    chamadas = []

    class FakeCursor:
        description = None

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql):
            pass

    class FakeConn(FakeCursor):
        def cursor(self):
            return FakeCursor()

    def falso(dsn, **kw):
        chamadas.append((dsn, kw))
        return FakeConn()

    monkeypatch.setattr(rodar_sql.psycopg, "connect", falso)

    rodar_sql.main(["-c", "select 1", "--schema", "teste"])

    dsn, kw = chamadas[0]
    assert dsn == "postgresql://x"
    assert kw["options"] == "-c search_path=teste"

    rodar_sql.main(["-c", "select 1"])

    dsn, kw = chamadas[1]
    assert dsn == "postgresql://x"
    assert "options" not in kw
