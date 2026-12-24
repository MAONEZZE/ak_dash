from app.fontes import login, postgres


def test_buscar_login_pelo_email_ignora_maiusculas(banco_teste):
    banco_teste("usuarios_login", [{"email": "pessoa@akeel.com.br", "senha_hash": "$2b$10$x"}])

    achado = login.buscar_login("Pessoa@Akeel.com.br ")
    nao_achado = login.buscar_login("outra@akeel.com.br")

    assert isinstance(achado["id"], int)
    assert achado["email"] == "pessoa@akeel.com.br"
    assert achado["senha_hash"] == "$2b$10$x"
    assert nao_achado is None


def test_sessao_criada_trocada_e_apagada_pelo_hash(banco_teste):
    banco_teste("usuarios_login", [{"email": "pessoa@akeel.com.br", "senha_hash": "$2b$10$x"}])
    u = login.buscar_login("pessoa@akeel.com.br")["id"]

    login.criar_sessao(u, "h1")
    primeira = login.trocar_refresh("h1", "h2")
    segunda = login.trocar_refresh("h1", "h3")
    login.apagar_sessao("h2")
    depois_de_apagar = login.trocar_refresh("h2", "h4")

    assert primeira == {"id_usuario": u, "email": "pessoa@akeel.com.br"}
    assert segunda is None
    assert depois_de_apagar is None
    assert postgres.consultar("select * from sessoes_login", tabela="sessoes_login") == []


def test_gravar_e_remover_usuario(banco_teste):
    login.gravar_usuario("Pessoa@Akeel.com.br", "hashA")
    login.gravar_usuario("pessoa@akeel.com.br", "hashB")

    usuarios = postgres.consultar("select * from usuarios_login", tabela="usuarios_login")
    assert len(usuarios) == 1
    assert usuarios[0]["senha_hash"] == "hashB"

    u = login.buscar_login("pessoa@akeel.com.br")["id"]
    login.criar_sessao(u, "h1")

    assert login.remover_usuario("pessoa@akeel.com.br") is True
    assert postgres.consultar("select * from usuarios_login", tabela="usuarios_login") == []
    assert postgres.consultar("select * from sessoes_login", tabela="sessoes_login") == []
    assert login.remover_usuario("x@y.z") is False
