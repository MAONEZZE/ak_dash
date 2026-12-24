from __future__ import annotations

import bcrypt

from app.fontes import login
from scripts import usuario_login


def test_criar_grava_hash_bcrypt_da_senha_e_remover_avisa_quando_nao_existe(monkeypatch, capsys):
    monkeypatch.setattr(usuario_login, "load_dotenv", lambda *a, **k: None)
    gravados = []
    monkeypatch.setattr(login, "gravar_usuario", lambda email, hash_: gravados.append((email, hash_)))
    monkeypatch.setattr(login, "remover_usuario", lambda email: False)

    assert usuario_login.main(["criar", "pessoa@akeel.com.br", "--senha", "s3nha"]) == 0
    assert usuario_login.main(["trocar-senha", "pessoa@akeel.com.br", "--senha", "nova"]) == 0
    assert usuario_login.main(["remover", "x@y.z"]) == 1

    (email1, hash1), (email2, hash2) = gravados
    assert email1 == "pessoa@akeel.com.br"
    assert bcrypt.checkpw(b"s3nha", hash1.encode())
    assert email2 == "pessoa@akeel.com.br"
    assert bcrypt.checkpw(b"nova", hash2.encode())
    assert "não encontrado: x@y.z" in capsys.readouterr().out
