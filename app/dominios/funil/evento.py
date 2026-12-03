"""Funil de Evento: etapas do Pipedrive de uma Imersão. Regras: docs/plans/funil-evento.md."""
from __future__ import annotations

from datetime import date, datetime, timezone

from app.cache import obter_ou_calcular
from app.config import settings
from app.dominios.funil import pipedrive
from app.fontes import pipedrive as api
from app.periodo import TZ_SP
from app.planilhas import normalizar

ZERADO = {"inscritos": 0, "onboarding_agendado": 0, "onboarding_realizado": 0, "vendas": 0}
OPCOES_ALMOCO_PAGO = frozenset({198, 199})  # 198 = Almoço Pago (2 dias), 199 = Almoço Pago (1 dia)


def data_do_evento_sp(texto: str) -> date:
    """Dia (em SP) do `event_date` do SED. Sem fuso = UTC (é como o SED grava)."""
    momento = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(TZ_SP).date()


def ids_etiquetas_do_evento(etiquetas: dict[int, str], data_evento: date) -> set[int]:
    """Etiquetas de negócio do evento: `imersao_DD/MM` ou `imersao_DD/MM/AAAA` (sem maiúsculas/acento)."""
    alvo = f"imersao_{data_evento:%d/%m}"
    aceitas = {alvo, f"{alvo}/{data_evento.year}"}
    return {i for i, texto in etiquetas.items() if normalizar(texto) in aceitas}


def contar_pipedrive_evento(
    ids_etiqueta: set[int], negocios: list[dict], estagios: dict[str, int | None]
) -> dict[str, int]:
    """Negócios do pipeline com etiqueta do evento: etapas pelo estágio atual, vendas pelos ganhos (retrato de agora)."""
    do_evento = [n for n in negocios if ids_etiqueta & set(n.get("label_ids") or [])]
    contagem = {
        etapa: sum(1 for n in do_evento if id_estagio is not None and n.get("stage_id") == id_estagio)
        for etapa, id_estagio in estagios.items()
    }
    return {**contagem, "vendas": sum(1 for n in do_evento if n.get("status") == "won")}


def contar_almocos_pagos(ids_etiqueta: set[int], negocios: list[dict], chave_campo: str) -> int:
    """Negócios com etiqueta do evento e opção de almoço pago (198 ou 199) no campo `chave_campo`."""
    return sum(
        1
        for n in negocios
        if ids_etiqueta & set(n.get("label_ids") or [])
        and OPCOES_ALMOCO_PAGO & set((n.get("custom_fields") or {}).get(chave_campo) or [])
    )


INSCRITOS_ZERADOS = {o: 0 for o in pipedrive.ORIGENS}


def contar_inscritos_por_origem(ids_etiqueta: set[int], negocios: list[dict]) -> dict[str, int]:
    """Inscritos do Funil SDR por origem: negócios com etiqueta do evento e da origem (LinkedIn, Instagram,
    Indicação), em qualquer estágio e status. Um negócio com duas origens conta nas duas."""
    contagem = dict(INSCRITOS_ZERADOS)
    for n in negocios:
        etiquetas = tuple(n.get("label_ids") or [])
        if ids_etiqueta & set(etiquetas):
            for origem in pipedrive.origens_das_etiquetas(etiquetas):
                contagem[origem] += 1
    return contagem


def _negocios_do_pipeline_principal() -> list[dict]:
    """Pipeline principal inteiro, em cache: Funil Evento e Almoços Pagos (de qualquer evento) usam a mesma busca."""
    if settings.pipe_id_pipeline_principal is None:
        raise api.PipedriveIndisponivel("PIPE_ID_PIPELINE_PRINCIPAL não configurado")
    id_pipeline = settings.pipe_id_pipeline_principal
    return obter_ou_calcular(
        f"pipedrive:pipeline:{id_pipeline}",
        settings.cache_ttl_metricas_segundos,
        lambda: api.negocios_atuais_no_pipeline(id_pipeline),
    )


def _buscar(data_evento: date) -> dict[str, int]:
    ids = ids_etiquetas_do_evento(api.etiquetas_de_negocio(), data_evento)
    if not ids:
        return dict(ZERADO)
    estagios = {
        "inscritos": settings.pipe_id_inscrito_pipeline_principal,
        "onboarding_agendado": settings.pipe_id_onboarding_agendado_pipeline_principal,
        "onboarding_realizado": settings.pipe_id_onboarding_realizado_pipeline_principal,
    }
    return contar_pipedrive_evento(ids, _negocios_do_pipeline_principal(), estagios)


def _buscar_almocos(data_evento: date) -> int:
    if settings.pipe_id_campo_almoco is None or settings.pipe_id_pipeline_principal is None:
        return 0
    ids = ids_etiquetas_do_evento(api.etiquetas_de_negocio(), data_evento)
    if not ids:
        return 0
    return contar_almocos_pagos(ids, _negocios_do_pipeline_principal(), settings.pipe_id_campo_almoco)


def _buscar_inscritos(data_evento: date) -> dict[str, int]:
    ids = ids_etiquetas_do_evento(api.etiquetas_de_negocio(), data_evento)
    if not ids:
        return dict(INSCRITOS_ZERADOS)
    return contar_inscritos_por_origem(ids, _negocios_do_pipeline_principal())


def buscar_inscritos_por_origem(data_evento: date) -> dict[str, int]:
    """Inscritos do Funil SDR agora: pipeline principal inteiro, filtrado pela etiqueta da imersão e pela da origem."""
    return api.ou_vazio(
        lambda: _buscar_inscritos(data_evento), dict(INSCRITOS_ZERADOS), "Pipedrive indisponível — inscritos do Funil SDR zerados"
    )


def buscar_almocos_pagos(data_evento: date) -> int:
    """Almoços pagos do evento agora: pipeline principal inteiro, filtrado pela etiqueta da imersão."""
    return api.ou_vazio(lambda: _buscar_almocos(data_evento), 0, "Pipedrive indisponível — almoços pagos zerados")


def buscar_pipedrive_evento(data_evento: date) -> dict[str, int]:
    """Retrato de agora do pipeline principal inteiro pela etiqueta `imersao_DD/MM`: Inscritos,
    Onboarding Agendado/Realizado (estágio atual) e Vendas (ganhos), sem filtro de data.
    Pipedrive fora do ar ou sem configuração: ZERADO + falha 'pipedrive' registrada (aviso na tela)."""
    return api.ou_vazio(lambda: _buscar(data_evento), dict(ZERADO), "Pipedrive indisponível — etapas do Funil Evento zeradas")
