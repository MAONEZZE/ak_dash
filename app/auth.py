"""Access token próprio: JWT HS256 assinado com JWT_SECRET, vale 1h. O refresh vive em sessoes_login (app/fontes/login.py).
"""
from __future__ import annotations

from datetime import datetime, timedelta

import jwt

from fastapi import Header, HTTPException

from app.config import settings

VALIDADE_ACCESS = timedelta(hours=1)


def _erro_401(mensagem: str) -> HTTPException:
    return HTTPException(
        status_code=401,
        detail={"erro": {"codigo": "nao_autenticado", "mensagem": mensagem}},
    )


def emitir_access_token(id_usuario: int, email: str, agora: datetime) -> str:
    return jwt.encode(
        {
            "sub": str(id_usuario),
            "email": email,
            "iat": int(agora.timestamp()),
            "exp": int((agora + VALIDADE_ACCESS).timestamp()),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )


def exigir_usuario(authorization: str = Header(default="")) -> dict:
    if not authorization.startswith("Bearer "):
        raise _erro_401("token ausente")
    token = authorization.removeprefix("Bearer ").strip()

    if not settings.jwt_secret:
        raise _erro_401("JWT_SECRET não configurado")
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise _erro_401("token inválido") from exc
