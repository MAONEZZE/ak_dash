from __future__ import annotations

import dataclasses
import hashlib

import bcrypt
from fastapi.testclient import TestClient

from app import auth
from app.fontes import login
from app.main import app


def test_entrar_com_senha_certa_e_errada(monkeypatch):
    monkeypatch.setattr(auth, "settings", dataclasses.replace(auth.settings, jwt_secret="segredo"))
    hash_senha = bcrypt.hashpw(b"certa", bcrypt.gensalt(4)).decode()

    def buscar_login(email):
        if email == "pessoa@akeel.com.br":
            return {"id": 7, "email": "pessoa@akeel.com.br", "senha_hash": hash_senha}
        return None

    sessoes: list[tuple] = []
    monkeypatch.setattr(login, "buscar_login", buscar_login)
    monkeypatch.setattr(login, "criar_sessao", lambda id_usuario, refresh_hash: sessoes.append((id_usuario, refresh_hash)))
    cliente = TestClient(app)

    certa = cliente.post("/auth/entrar", json={"email": "pessoa@akeel.com.br", "senha": "certa"})
    assert certa.status_code == 200
    corpo = certa.json()
    assert auth.exigir_usuario(f"Bearer {corpo['access_token']}")["sub"] == "7"
    assert isinstance(corpo["refresh_token"], str) and len(corpo["refresh_token"]) >= 40
    assert corpo["email"] == "pessoa@akeel.com.br"
    assert sessoes == [(7, hashlib.sha256(corpo["refresh_token"].encode()).hexdigest())]

    erro_esperado = {"erro": {"codigo": "credenciais_invalidas", "mensagem": "Email ou senha inválidos."}}

    errada = cliente.post("/auth/entrar", json={"email": "pessoa@akeel.com.br", "senha": "errada"})
    assert errada.status_code == 401
    assert errada.json() == erro_esperado

    desconhecido = cliente.post("/auth/entrar", json={"email": "outra@akeel.com.br", "senha": "certa"})
    assert desconhecido.status_code == 401
    assert desconhecido.json() == erro_esperado

    assert len(sessoes) == 1  # só a senha certa cria sessão
