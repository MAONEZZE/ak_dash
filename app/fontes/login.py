"""Login próprio: usuários e sessões no Postgres. Erro sobe, porque login sem banco tem que falhar alto, não virar 'senha inválida'."""
from __future__ import annotations

from app.fontes import postgres


def buscar_login(email: str) -> dict | None:
    linhas = postgres.executar(
        "select id, email, senha_hash from usuarios_login where email = %s",
        [email.strip().lower()],
    )
    return linhas[0] if linhas else None


def gravar_usuario(email: str, senha_hash: str) -> None:
    postgres.executar(
        "insert into usuarios_login (email, senha_hash) values (%s, %s) "
        "on conflict (email) do update set senha_hash = excluded.senha_hash",
        [email.strip().lower(), senha_hash],
    )


def remover_usuario(email: str) -> bool:
    linhas = postgres.executar(
        "delete from usuarios_login where email = %s returning id",
        [email.strip().lower()],
    )
    return bool(linhas)


def criar_sessao(id_usuario: int, refresh_hash: str) -> None:
    postgres.executar(
        "insert into sessoes_login (id_usuario, refresh_hash) values (%s, %s)",
        [id_usuario, refresh_hash],
    )


def trocar_refresh(hash_atual: str, hash_novo: str) -> dict | None:
    linhas = postgres.executar(
        "update sessoes_login s set refresh_hash = %s, usado_em = now() "
        "from usuarios_login u where s.refresh_hash = %s and u.id = s.id_usuario "
        "returning s.id_usuario, u.email",
        [hash_novo, hash_atual],
    )
    return linhas[0] if linhas else None


def apagar_sessao(refresh_hash: str) -> None:
    postgres.executar("delete from sessoes_login where refresh_hash = %s", [refresh_hash])
