"""exigir_usuario aceita o access token próprio e recusa vencido, adulterado ou ausente."""
from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi import HTTPException

from app import auth


def test_exigir_usuario_valida_token_proprio(monkeypatch):
    monkeypatch.setattr(auth, "settings", dataclasses.replace(auth.settings, jwt_secret="segredo"))
    token = auth.emitir_access_token(7, "pessoa@akeel.com.br", agora=datetime.now(UTC))

    usuario = auth.exigir_usuario(f"Bearer {token}")
    assert usuario["sub"] == "7"
    assert usuario["email"] == "pessoa@akeel.com.br"

    vencido = auth.emitir_access_token(
        7, "pessoa@akeel.com.br", agora=datetime.now(UTC) - timedelta(hours=2)
    )
    payload = {
        "sub": "7",
        "email": "pessoa@akeel.com.br",
        "iat": int(datetime.now(UTC).timestamp()),
        "exp": int((datetime.now(UTC) + timedelta(hours=1)).timestamp()),
    }
    adulterado = jwt.encode(payload, "outro", algorithm="HS256")

    for authorization in [f"Bearer {vencido}", f"Bearer {adulterado}", ""]:
        with pytest.raises(HTTPException) as erro:
            auth.exigir_usuario(authorization)
        assert erro.value.status_code == 401
        assert erro.value.detail["erro"]["codigo"] == "nao_autenticado"
