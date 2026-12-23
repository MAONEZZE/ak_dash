from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime

import bcrypt
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import auth
from app.fontes import login

router = APIRouter(prefix="/auth", tags=["login"])


class Credenciais(BaseModel):
    email: str
    senha: str


class Tokens(BaseModel):
    access_token: str
    refresh_token: str
    email: str


def _novo_par(id_usuario: int, email: str) -> tuple[Tokens, str]:
    refresh = secrets.token_urlsafe(48)
    access = auth.emitir_access_token(id_usuario, email, agora=datetime.now(UTC))
    return Tokens(access_token=access, refresh_token=refresh, email=email), hashlib.sha256(refresh.encode()).hexdigest()


@router.post("/entrar")
def entrar(credenciais: Credenciais) -> Tokens:
    usuario = login.buscar_login(credenciais.email)
    if usuario is None or not bcrypt.checkpw(credenciais.senha.encode(), usuario["senha_hash"].encode()):
        raise HTTPException(
            status_code=401,
            detail={"erro": {"codigo": "credenciais_invalidas", "mensagem": "Email ou senha inválidos."}},
        )
    tokens, refresh_hash = _novo_par(usuario["id"], usuario["email"])
    login.criar_sessao(usuario["id"], refresh_hash)
    return tokens
