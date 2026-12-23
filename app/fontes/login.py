"""Login próprio: usuários e sessões no Postgres. Erro sobe, porque login sem banco tem que falhar alto, não virar 'senha inválida'."""
from __future__ import annotations

from app.fontes import postgres


def buscar_login(email: str) -> dict | None:
    linhas = postgres.executar(
        "select id, email, senha_hash from usuarios_login where email = %s",
        [email.strip().lower()],
    )
    return linhas[0] if linhas else None
