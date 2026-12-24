from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime

import bcrypt
from fastapi import APIRouter, HTTPException, Response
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


class Renovacao(BaseModel):
    refresh_token: str


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _novo_refresh() -> str:
    return secrets.token_urlsafe(48)


def _tokens(id_usuario: int, email: str, refresh: str) -> Tokens:
    access = auth.emitir_access_token(id_usuario, email, agora=datetime.now(UTC))
    return Tokens(access_token=access, refresh_token=refresh, email=email)


@router.post("/entrar")
def entrar(credenciais: Credenciais) -> Tokens:
    usuario = login.buscar_login(credenciais.email)
    if usuario is None or not bcrypt.checkpw(credenciais.senha.encode(), usuario["senha_hash"].encode()):
        raise HTTPException(
            status_code=401,
            detail={"erro": {"codigo": "credenciais_invalidas", "mensagem": "Email ou senha inválidos."}},
        )
    refresh = _novo_refresh()
    login.criar_sessao(usuario["id"], _sha(refresh))
    return _tokens(usuario["id"], usuario["email"], refresh)


@router.post("/renovar")
def renovar(renovacao: Renovacao) -> Tokens:
    refresh = _novo_refresh()
    dono = login.trocar_refresh(_sha(renovacao.refresh_token), _sha(refresh))
    if dono is None:
        raise HTTPException(
            status_code=401,
            detail={"erro": {"codigo": "sessao_invalida", "mensagem": "Sessão encerrada."}},
        )
    return _tokens(dono["id_usuario"], dono["email"], refresh)


@router.post("/sair", status_code=204)
def sair(renovacao: Renovacao) -> Response:
    login.apagar_sessao(_sha(renovacao.refresh_token))
    return Response(status_code=204)
