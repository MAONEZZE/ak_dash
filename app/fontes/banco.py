"""Cliente PostgREST mínimo — hoje só o Supabase do SED (app/fontes/sed.py). Só leitura, sem ORM.

O header `Accept-Profile` é o que o PostgREST exige pra selecionar schema fora do
padrão `public`; o schema vem sempre de quem chama.

Sem credencial configurada, ou se a consulta falhar (tabela ainda não
existe, coluna ainda não existe, rede fora, RLS bloqueando), devolve lista
vazia — todo domínio decide sozinho como degradar "sem dado" a partir daí.

PostgREST devolve no máximo 1000 linhas por request por padrão — `query()`
pagina sozinho com `limit`/`offset` até a página vir incompleta, então quem
chama nunca precisa se preocupar com truncamento silencioso.

Falha de rede (timeout, conexão caída) ganha UMA nova tentativa antes de
degradar — o Supabase às vezes passa de 10s numa consulta que normalmente
leva 0,3s. Toda degradação conta em `falhas_na_thread()`, que o cache usa
pra não guardar um resultado vazio por falha como se fosse dado real.
"""
from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

import httpx

logger = logging.getLogger(__name__)

_TAMANHO_PAGINA = 1000
_TENTATIVAS = 2

_local = threading.local()


def falhas_na_thread() -> int:
    """Quantas consultas degradaram pra vazio nesta thread desde que ela subiu.

    Por thread porque o FastAPI roda endpoint síncrono num pool de threads:
    um contador global pegaria a falha de outra requisição.
    """
    return getattr(_local, "falhas", 0)


def iniciar_registro_de_falhas() -> None:
    """Zera a lista de tabelas que falharam nesta thread — chamado no começo

    de cada requisição, já que o pool de threads do FastAPI reaproveita
    thread entre requisições.
    """
    _local.tabelas_com_falha = []


def tabelas_com_falha() -> list[str]:
    """Tabelas que degradaram pra vazio desde `iniciar_registro_de_falhas` —

    viram aviso visível no dash, em vez de um 0 silencioso.
    """
    return list(dict.fromkeys(getattr(_local, "tabelas_com_falha", [])))


def em_paralelo(*tarefas: Callable[[], Any]) -> list[Any]:
    """Roda as tarefas (consultas independentes) ao mesmo tempo e devolve os resultados na ordem.

    As falhas registradas nas threads filhas voltam para a thread de quem chamou: sem isso, uma
    tabela fora do ar numa consulta paralela sumia do aviso `fonte_indisponivel` da resposta.
    Exceção numa tarefa sobe para quem chamou, como subiria rodando em sequência.
    """
    def rodar(tarefa: Callable[[], Any]) -> tuple[Any, int, list[str]]:
        iniciar_registro_de_falhas()
        antes = falhas_na_thread()
        resultado = tarefa()
        return resultado, falhas_na_thread() - antes, tabelas_com_falha()

    with ThreadPoolExecutor(max_workers=max(1, len(tarefas))) as executor:
        saidas = list(executor.map(rodar, tarefas))
    for _, falhas, tabelas in saidas:
        _local.falhas = falhas_na_thread() + falhas
        _local.tabelas_com_falha = [*getattr(_local, "tabelas_com_falha", []), *tabelas]
    return [resultado for resultado, _, _ in saidas]


def registrar_falha(fonte: str) -> None:
    """Fonte externa (ex.: Pipedrive) que degradou para vazio: conta em `falhas_na_thread` (o cache não guarda) e vira aviso `fonte_indisponivel:<fonte>`."""
    _local.falhas = falhas_na_thread() + 1
    _local.tabelas_com_falha = [*getattr(_local, "tabelas_com_falha", []), fonte]


# Um cliente para o processo todo: reaproveita a conexão TLS entre consultas (abrir uma
# conexão nova por consulta custava ~25% do tempo). `httpx.Client` é seguro entre threads.
_cliente = httpx.Client(limits=httpx.Limits(max_connections=32, max_keepalive_connections=16))


def _get(url: str, params: dict[str, str], headers: dict[str, str]) -> httpx.Response:
    for tentativa in range(1, _TENTATIVAS + 1):
        try:
            return _cliente.get(url, params=params, headers=headers, timeout=10.0)
        except httpx.TransportError:
            if tentativa == _TENTATIVAS:
                raise
            logger.info("Consulta Supabase %s falhou na tentativa %d — tentando de novo", url, tentativa)
    raise AssertionError("inalcançável")


def query(
    tabela: str,
    filtros: dict[str, str] | None = None,
    colunas: str = "*",
    *,
    schema: str,
    url_base: str | None,
    service_key: str | None,
) -> list[dict]:
    """`filtros` é passado direto pro PostgREST — cada valor já inclui o operador

    (ex: `{"active": "eq.true"}`, `{"id_user": "in.(1,2,3)"}`), sem prefixo
    automático de `eq.`. Duas condições no mesmo campo (ex: `data` com
    `gte.`/`lte.`) vão juntas em `{"and": "(data.gte.X,data.lte.Y)"}` — chave
    de dict não repete.

    `schema`, `url_base` e `service_key` são obrigatórios: quem chama diz em qual
    projeto Supabase lê (hoje só o SED — ver `settings.supabase_inscricoes_*`).
    """
    if not url_base or not service_key:
        _local.tabelas_com_falha = [*getattr(_local, "tabelas_com_falha", []), tabela]
        return []

    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
        "Accept-Profile": schema,
    }

    linhas: list[dict] = []
    offset = 0
    try:
        while True:
            params: dict[str, str] = {
                "select": colunas,
                **(filtros or {}),
                "limit": str(_TAMANHO_PAGINA),
                "offset": str(offset),
            }
            resposta = _get(f"{url_base}/rest/v1/{tabela}", params, headers)
            resposta.raise_for_status()
            pagina = resposta.json()
            linhas.extend(pagina)
            if len(pagina) < _TAMANHO_PAGINA:
                break
            offset += _TAMANHO_PAGINA
        return linhas
    except httpx.HTTPError:
        _local.falhas = falhas_na_thread() + 1
        _local.tabelas_com_falha = [*getattr(_local, "tabelas_com_falha", []), tabela]
        logger.warning("Consulta Supabase à tabela '%s' falhou — degradando para vazio", tabela, exc_info=True)
        return []
