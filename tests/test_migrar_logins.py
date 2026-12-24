from __future__ import annotations

from scripts import migrar_logins


def test_logins_validos_vem_em_minusculas_e_sem_hash_vazio():
    registros = [
        {"email": "Pessoa@Akeel.com.br", "encrypted_password": "$2a$10$abc"},
        {"email": "sem@senha.com", "encrypted_password": ""},
        {"email": None, "encrypted_password": "$2a$10$x"},
    ]

    assert migrar_logins.logins_validos(registros) == [("pessoa@akeel.com.br", "$2a$10$abc")]
