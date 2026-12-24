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


def test_renovar_troca_o_refresh_e_recusa_o_antigo(monkeypatch):
    monkeypatch.setattr(auth, "settings", dataclasses.replace(auth.settings, jwt_secret="segredo"))
    hash_r1 = hashlib.sha256(b"r1").hexdigest()
    trocas: list[tuple] = []

    def trocar_refresh(atual, novo):
        trocas.append((atual, novo))
        if atual == hash_r1:
            return {"id_usuario": 7, "email": "pessoa@akeel.com.br"}
        return None

    monkeypatch.setattr(login, "trocar_refresh", trocar_refresh)
    cliente = TestClient(app)

    nova = cliente.post("/auth/renovar", json={"refresh_token": "r1"})
    assert nova.status_code == 200
    corpo = nova.json()
    assert corpo["refresh_token"] != "r1"
    assert auth.exigir_usuario(f"Bearer {corpo['access_token']}")["sub"] == "7"
    assert corpo["email"] == "pessoa@akeel.com.br"
    assert trocas == [(hash_r1, hashlib.sha256(corpo["refresh_token"].encode()).hexdigest())]

    velha = cliente.post("/auth/renovar", json={"refresh_token": "velho"})
    assert velha.status_code == 401
    assert velha.json()["erro"]["codigo"] == "sessao_invalida"


def test_sair_apaga_a_sessao_e_responde_204(monkeypatch):
    apagadas: list[str] = []
    monkeypatch.setattr(login, "apagar_sessao", lambda refresh_hash: apagadas.append(refresh_hash))
    cliente = TestClient(app)

    resposta = cliente.post("/auth/sair", json={"refresh_token": "r1"})

    assert resposta.status_code == 204
    assert resposta.content == b""
    assert apagadas == [hashlib.sha256(b"r1").hexdigest()]


def test_navegador_pode_fazer_post_nas_rotas_de_login():
    # O front chama /auth/* com POST + JSON: o navegador manda o preflight OPTIONS
    # antes, e o CORS do BFF (que só liberava GET) respondia 400 — o login nem saía.
    origem = app_origem_permitida()
    for rota in ("/auth/entrar", "/auth/renovar", "/auth/sair"):
        resposta = TestClient(app).options(
            rota,
            headers={
                "Origin": origem,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert resposta.status_code == 200, rota
        assert "POST" in resposta.headers["access-control-allow-methods"]


def app_origem_permitida() -> str:
    from app.config import settings

    return settings.cors_origins[0]
