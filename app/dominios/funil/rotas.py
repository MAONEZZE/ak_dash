from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import exigir_usuario
from app.cache import obter_ou_calcular
from app.config import donos_sdr, etiqueta_pessoa, settings
from app.dominios.funil import evento as funil_evento, oportunidades, pipedrive, sdr, seller
from app.dominios.funil.banco import buscar_contas
from app.dominios.funil.recordes import INICIO_HISTORICO, recordes
from app.dominios.geral.banco import (
    buscar_evento,
    buscar_proxima_imersao,
    buscar_proximo_evento,
    contar_comparecimento,
    contar_inscritos_no_periodo,
    listar_imersoes,
    listar_proximos_eventos,
)
from app.dominios.pessoas.banco import listar_ativas
from app.fontes import supabase
from app.fontes.banco import em_paralelo, iniciar_registro_de_falhas, tabelas_com_falha
from app.metas import buscar_metas
from app.periodo import TZ_SP, dias_uteis_meta, eh_mes_inteiro, hoje_sp, resolver_periodo
from app.planilhas import COLUNAS_POR_TABELA, normalizar

# Pendentes + aprovados + rejeitados: badge do ranking da /sdr e velocímetro do Funil SDR.
STATUS_INSCRICOES_SED = ("approved", "pending", "rejected")

router = APIRouter(tags=["funil"])

# Oportunidades do dia na /sdr: cache curto, porque o temporizador de cada lead é de 5 minutos.
TTL_OPORTUNIDADES_SEGUNDOS = 20

CANAIS = ("linkedin", "instagram")

# Id de evento do SED (uuid): vai dentro do filtro do PostgREST, então só letras, dígitos e hífen.
ID_EVENTO_VALIDO = re.compile(r"^[A-Za-z0-9-]{1,64}$")

# Nos filtros de dia e de semana o gráfico mostra os 7 dias até o fim do filtro (ou até
# hoje, na semana corrente). Sem isso, o dia e a segunda-feira viram um ponto só, sem linha.
# Volta 6 dias antes do início: cobre os 7 dias até qualquer dia da semana.
DIAS_SERIE_CURTA = 7


def _inicio_serie(p):
    if p.granularidade in ("dia", "semana"):
        return p.inicio - timedelta(days=DIAS_SERIE_CURTA - 1)
    return p.inicio


def _pipedrive(p):
    """Dados do Pipedrive do período (com os dias da série), uma busca compartilhada pelas três páginas de funil."""
    inicio = _inicio_serie(p)
    return obter_ou_calcular(
        f"pipedrive:{inicio}:{p.fim}",
        settings.cache_ttl_metricas_segundos,
        lambda: pipedrive.buscar_pipedrive(inicio, p.fim),
    )


def _contas_do_canal(canal: str, p):
    """Contas do canal (planilha) com as métricas do Pipedrive aplicadas, e o que não tem conta (`sem_conta`)."""
    def contas_da_planilha():
        return obter_ou_calcular(
            f"funil:{canal}:{p.inicio}:{p.fim}",
            settings.cache_ttl_metricas_segundos,
            lambda: buscar_contas(canal, p.inicio, p.fim, _inicio_serie(p)),
        )

    if canal not in pipedrive.METRICAS_POR_CANAL:  # canal só da planilha: nem consulta o Pipedrive
        return contas_da_planilha(), {k: 0 for k in COLUNAS_POR_TABELA["metricas_contas"]}
    contas, dados = em_paralelo(contas_da_planilha, lambda: _pipedrive(p))
    return pipedrive.aplicar_em_contas(contas, dados, canal, p.inicio, lambda nome: etiqueta_pessoa(canal, nome))


def _captados_dos_sellers_do_canal(canal: str, inicio: date, fim: date) -> int:
    """Números captados do canal na fonte do ranking de seller (`vw_metricas`, cargo seller): soma dos sellers donos das contas do canal."""

    def calcular() -> int:
        ids = sorted({c["id_seller"] for c in supabase.ler_contas_do_canal(canal) if c.get("id_seller") is not None})
        if not ids:
            return 0
        linhas = supabase.ler_metricas_do_cargo("seller", ids, inicio, fim)
        return sum(int(r["valor"]) for r in linhas if r.get("metrica") == "numeros_captados" and r.get("valor") is not None)

    return obter_ou_calcular(f"captados-sellers:{canal}:{inicio}:{fim}", settings.cache_ttl_metricas_segundos, calcular)


def _resolver_periodo_ou_400(granularidade: str, periodo: str):
    try:
        return resolver_periodo(granularidade, periodo)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"erro": {"codigo": "parametro_invalido", "mensagem": str(exc)}},
        ) from exc


def _buscar_evento_da_pagina(evento: str | None, ttl: int):
    """Evento escolhido no filtro ou, sem escolha, o próximo (SED, qualquer título), fora do filtro de período."""
    if evento is None:
        return obter_ou_calcular("evento:proximo", ttl, lambda: buscar_proximo_evento(datetime.now(TZ_SP)))
    return obter_ou_calcular(f"evento:{evento}", ttl, lambda: buscar_evento(evento))


@router.get("/funil/{canal}")
def get_funil(
    canal: str,
    granularidade: str = Query(...),
    periodo: str = Query(...),
    _usuario: dict = Depends(exigir_usuario),
) -> dict:
    if canal not in CANAIS:
        raise HTTPException(
            status_code=404,
            detail={"erro": {"codigo": "canal_invalido", "mensagem": "canal deve ser linkedin ou instagram"}},
        )
    iniciar_registro_de_falhas()
    p = _resolver_periodo_ou_400(granularidade, periodo)
    (contas, sem_conta), pessoas, metas, captados_total = em_paralelo(
        lambda: _contas_do_canal(canal, p),
        lambda: obter_ou_calcular("pessoas:ativas", settings.cache_ttl_pessoas_segundos, listar_ativas),
        lambda: obter_ou_calcular("metas", settings.cache_ttl_metricas_segundos, buscar_metas),
        # Instagram: o total vem da fonte do ranking de seller; por perfil continua o Pipedrive.
        lambda: _captados_dos_sellers_do_canal(canal, p.inicio, p.fim) if canal == "instagram" else None,
    )

    # Mês inteiro: META_NUM_CAPTADOS_MES em cada canal. Outros filtros: soma das diárias dos sellers do canal × dias.
    if eh_mes_inteiro(p.inicio, p.fim):
        meta = settings.meta_num_captados_mes  # fixa por canal, sem somar sellers
    else:
        ids_seller = {c.id_seller for c in contas if c.id_seller is not None}
        ids = [int(pessoa.id) for pessoa in pessoas if pessoa.cargo == "seller" and int(pessoa.id) in ids_seller]
        meta = metas.somar(p.inicio, p.fim, ids, "seller", "numeros_captados") if ids else None

    return {
        "periodo": {"granularidade": p.granularidade, "inicio": p.inicio.isoformat(), "fim": p.fim.isoformat()},
        "avisos": [f"fonte_indisponivel:{t}" for t in tabelas_com_falha()],
        "contas": [
            {"id_conta": str(c.id_conta), "nome": c.nome, "metricas": c.metricas, "serie": c.serie} for c in contas
        ],
        "sem_conta": sem_conta,
        # Total do canal quando não é a soma das contas (Instagram: ranking de seller). `None` = somar as contas.
        "numeros_captados_total": captados_total,
        "meta_numeros_captados": meta,
    }


@router.get("/funil-sdr/eventos")
def get_eventos_funil_sdr(_usuario: dict = Depends(exigir_usuario)) -> dict:
    """Opções do filtro de evento (header, só habilitado na página Funil SDR)."""
    iniciar_registro_de_falhas()
    eventos = obter_ou_calcular(
        "eventos:proximos", settings.cache_ttl_metricas_segundos, lambda: listar_proximos_eventos(datetime.now(TZ_SP))
    )
    return {"eventos": eventos, "avisos": [f"fonte_indisponivel:{t}" for t in tabelas_com_falha()]}


@router.get("/funil-evento/eventos")
def get_eventos_funil_evento(_usuario: dict = Depends(exigir_usuario)) -> dict:
    """Opções do filtro de evento na página Funil Evento: só Imersões, passadas e futuras."""
    iniciar_registro_de_falhas()
    eventos = obter_ou_calcular("eventos:imersoes", settings.cache_ttl_metricas_segundos, listar_imersoes)
    return {"eventos": eventos, "avisos": [f"fonte_indisponivel:{t}" for t in tabelas_com_falha()]}


@router.get("/funil-sdr")
def get_funil_sdr(
    granularidade: str = Query(...),
    periodo: str = Query(...),
    evento: str | None = Query(None),
    _usuario: dict = Depends(exigir_usuario),
) -> dict:
    if evento is not None and not ID_EVENTO_VALIDO.match(evento):
        raise HTTPException(
            status_code=400,
            detail={"erro": {"codigo": "parametro_invalido", "mensagem": "evento inválido"}},
        )
    iniciar_registro_de_falhas()
    p = _resolver_periodo_ou_400(granularidade, periodo)
    ttl = settings.cache_ttl_metricas_segundos

    # Tudo que não depende de outra consulta vai ao mesmo tempo.
    linhas, metas, pessoas, dados_pipedrive, dados_evento, captados_instagram = em_paralelo(
        lambda: obter_ou_calcular(
            f"funil-sdr:{p.inicio}:{p.fim}", ttl, lambda: sdr.buscar_metricas_funil_sdr(_inicio_serie(p), p.fim)
        ),
        lambda: obter_ou_calcular("metas-funil-sdr", ttl, sdr.buscar_metas_funil_sdr),
        lambda: obter_ou_calcular("pessoas:ativas", settings.cache_ttl_pessoas_segundos, listar_ativas),
        lambda: _pipedrive(p),
        lambda: _buscar_evento_da_pagina(evento, ttl),
        lambda: _captados_dos_sellers_do_canal("instagram", p.inicio, p.fim),
    )
    sdrs = sorted(
        (
            {"id": int(pessoa.id), "nome": pessoa.nome, "imagem_url": pessoa.imagem_url}
            for pessoa in pessoas
            if pessoa.cargo == "sdr"
        ),
        key=lambda s: s["id"],
    )
    # Abordagens, respondidos e indicações dos SDRs vêm do Pipedrive, não da planilha.
    id_dash_por_dono = {
        dono: int(pessoa.id)
        for dono, nome in donos_sdr().items()
        for pessoa in pessoas
        if pessoa.cargo == "sdr" and normalizar(pessoa.nome) == nome
    }
    sem_metricas_pipedrive = [{k: v for k, v in l.items() if k not in pipedrive.METRICAS_SDR} for l in linhas]
    linhas = sem_metricas_pipedrive + pipedrive.linhas_sdr(dados_pipedrive, id_dash_por_dono)
    corpo = sdr.montar_resposta(
        p,
        sdrs,
        linhas,
        metas,
        hoje=hoje_sp(),
        agora=datetime.now(TZ_SP),
        expediente_inicio=settings.expediente_inicio,
        expediente_fim=settings.expediente_fim,
    )
    hoje = hoje_sp()
    precisa_inscritos_hoje = p.granularidade in ("dia", "semana") and dados_evento is not None and bool(dados_evento.data)
    inscritos_periodo, inscritos_hoje = (0, 0) if dados_evento is None else em_paralelo(
        lambda: obter_ou_calcular(
            f"evento:{dados_evento.id}:inscritos:{p.inicio}:{p.fim}:todos",
            ttl,
            lambda: contar_inscritos_no_periodo(dados_evento.id, p.inicio, p.fim, status=STATUS_INSCRICOES_SED),
        ),
        lambda: obter_ou_calcular(
            f"evento:{dados_evento.id}:inscritos:{hoje}:{hoje}:todos",
            ttl,
            lambda: contar_inscritos_no_periodo(dados_evento.id, hoje, hoje, status=STATUS_INSCRICOES_SED),
        )
        if precisa_inscritos_hoje
        else 0,
    )
    # Meta do velocímetro: dia e semana saem do que falta para a capacidade ÷ dias até o evento
    # (sem data do evento, sem meta); mês, ano e custom = a capacidade.
    meta_velocimetro = None if dados_evento is None else dados_evento.capacidade
    if p.granularidade in ("dia", "semana") and dados_evento is not None:
        meta_velocimetro = None
        if dados_evento.data:
            meta_velocimetro = sdr.meta_velocimetro_inscricoes(
                p.granularidade,
                dados_evento.capacidade,
                dados_evento.inscritos - inscritos_hoje,
                funil_evento.data_do_evento_sp(dados_evento.data),
                hoje,
            )
    return {
        **corpo,
        "funis": pipedrive.funis_por_origem(
            dados_pipedrive, p.inicio, captados_instagram
        ),
        "evento": None
        if dados_evento is None
        else {
            "id": dados_evento.id,
            "titulo": dados_evento.titulo,
            "data": dados_evento.data,
            # Os 3 status (pendente, aprovado, rejeitado), como na Geral.
            "inscritos": dados_evento.inscritos,
            # Os mesmos inscritos, só os feitos dentro do filtro de data (velocímetro).
            "inscritos_periodo": inscritos_periodo,
            "aprovados": dados_evento.aprovados,
            "pendentes": dados_evento.pendentes,
            "rejeitados": dados_evento.rejeitados,
            "capacidade": dados_evento.capacidade,
            # Meta do velocímetro no filtro atual (ver `sdr.meta_velocimetro_inscricoes`).
            "meta_velocimetro": meta_velocimetro,
        },
        "avisos": [f"fonte_indisponivel:{t}" for t in tabelas_com_falha()],
    }


@router.get("/sdr")
def get_pagina_sdr(
    granularidade: str = Query(...),
    periodo: str = Query(...),
    evento: str | None = Query(None),
    _usuario: dict = Depends(exigir_usuario),
) -> dict:
    if evento is not None and not ID_EVENTO_VALIDO.match(evento):
        raise HTTPException(
            status_code=400,
            detail={"erro": {"codigo": "parametro_invalido", "mensagem": "evento inválido"}},
        )
    iniciar_registro_de_falhas()
    p = _resolver_periodo_ou_400(granularidade, periodo)
    ttl = settings.cache_ttl_metricas_segundos

    linhas, metas, pessoas, ligacoes, dados_evento = em_paralelo(
        lambda: obter_ou_calcular(
            f"pagina-sdr:linhas:{p.inicio}:{p.fim}", ttl, lambda: sdr.buscar_metricas_funil_sdr(p.inicio, p.fim)
        ),
        lambda: obter_ou_calcular("metas-funil-sdr", ttl, sdr.buscar_metas_funil_sdr),
        lambda: obter_ou_calcular("pessoas:ativas", settings.cache_ttl_pessoas_segundos, listar_ativas),
        lambda: obter_ou_calcular(
            f"pagina-sdr:ligacoes:{p.inicio}:{p.fim}", ttl, lambda: sdr.buscar_ligacoes_sdr(p.inicio, p.fim)
        ),
        lambda: _buscar_evento_da_pagina(evento, ttl),
    )

    # Janela de inscrição do evento: da primeira inscrição até a véspera, sem domingos.
    dias: list[date] = []
    primeira: date | None = None
    if dados_evento is not None and dados_evento.data:
        primeira = obter_ou_calcular(
            f"evento:{dados_evento.id}:primeira-inscricao", ttl, lambda: sdr.data_primeira_inscricao(dados_evento.id)
        )
        dias = sdr.dias_da_janela_do_evento(primeira, funil_evento.data_do_evento_sp(dados_evento.data))
    linhas_janela = (
        obter_ou_calcular(
            f"pagina-sdr:linhas:{dias[0]}:{dias[-1]}", ttl, lambda: sdr.buscar_metricas_funil_sdr(dias[0], dias[-1])
        )
        if dias
        else []
    )

    sdrs = sorted(
        (
            {"id": int(pessoa.id), "nome": pessoa.nome, "imagem_url": pessoa.imagem_url}
            for pessoa in pessoas
            if pessoa.cargo == "sdr"
        ),
        key=lambda s: s["id"],
    )
    evento_dict = (
        None
        if dados_evento is None
        else {"id": dados_evento.id, "titulo": dados_evento.titulo, "data": dados_evento.data, "capacidade": dados_evento.capacidade}
    )
    # Card "Ranking SDR": inscrições da planilha (metricas_funil_sdr), meta e badge (inscritos do evento no SED) no período do filtro.
    hoje = hoje_sp()
    janela_meta = (p.inicio, p.fim)
    inscritos_sed_mes = None if dados_evento is None else obter_ou_calcular(
        f"pagina-sdr:inscritos-sed:{dados_evento.id}:{p.inicio}:{p.fim}",
        ttl,
        lambda: contar_inscritos_no_periodo(dados_evento.id, p.inicio, p.fim, status=STATUS_INSCRICOES_SED),
    )
    inscricoes_mes = sdr.inscricoes_do_mes(linhas, [s["id"] for s in sdrs], hoje)
    historico = obter_ou_calcular(
        f"pagina-sdr:linhas:{INICIO_HISTORICO}:{hoje}", ttl, lambda: sdr.buscar_metricas_funil_sdr(INICIO_HISTORICO, hoje)
    )
    valores = [(int(l["id_user"]), str(l["data"])[:10], l["inscricoes_realizadas"]) for l in historico]
    return {
        **sdr.montar_resposta_pagina_sdr(
            p, sdrs, linhas, linhas_janela, ligacoes, metas, evento_dict, dias, hoje=hoje,
            mes_ranking=janela_meta,
            janela_meta=janela_meta,
            inscricoes_mes=inscricoes_mes,
            inscritos_sed_mes=inscritos_sed_mes,
        ),
        "recordes": recordes(valores, [s["id"] for s in sdrs]),
        # Previsão de fechamento do ranking: hoje conta inteiro; mês inteiro = DIAS_MES.
        "dias_uteis": dias_uteis_meta(p.inicio, p.fim, hoje),
        "ote_100": settings.ote_100,
        "avisos": [f"fonte_indisponivel:{t}" for t in tabelas_com_falha()],
    }


@router.get("/sdr/oportunidades")
def get_oportunidades_sdr(_usuario: dict = Depends(exigir_usuario)) -> dict:
    """2ª página do card do ranking da /sdr: oportunidades novas de hoje (LinkedIn e Instagram) no Pipedrive. Sem filtro: é sempre hoje."""
    iniciar_registro_de_falhas()
    hoje = hoje_sp()
    lista = obter_ou_calcular(
        f"sdr:oportunidades:{hoje}", TTL_OPORTUNIDADES_SEGUNDOS, lambda: oportunidades.buscar_oportunidades_do_dia(hoje)
    )
    return {
        # Relógio do servidor: o front corrige o relógio da TV antes de contar os 5 minutos.
        "agora": datetime.now(TZ_SP).isoformat(),
        "oportunidades": lista,
        "avisos": [f"fonte_indisponivel:{t}" for t in tabelas_com_falha()],
    }


@router.get("/seller")
def get_pagina_seller(
    granularidade: str = Query(...),
    periodo: str = Query(...),
    _usuario: dict = Depends(exigir_usuario),
) -> dict:
    iniciar_registro_de_falhas()
    p = _resolver_periodo_ou_400(granularidade, periodo)
    hoje = hoje_sp()
    ttl = settings.cache_ttl_metricas_segundos
    pessoas, metas, contas_linkedin, contas_instagram, negocios = em_paralelo(
        lambda: obter_ou_calcular("pessoas:ativas", settings.cache_ttl_pessoas_segundos, listar_ativas),
        lambda: obter_ou_calcular("metas", ttl, buscar_metas),
        lambda: supabase.ler_contas_do_canal("linkedin"),
        lambda: supabase.ler_contas_do_canal("instagram"),
        # Uma busca só (todo o histórico) serve o período e os recordes.
        lambda: obter_ou_calcular(
            f"pipedrive:criados:{INICIO_HISTORICO}", ttl, lambda: seller.buscar_negocios_criados(INICIO_HISTORICO)
        ),
    )
    sellers = sorted(
        ({"id": int(x.id), "nome": x.nome, "imagem_url": x.imagem_url} for x in pessoas if x.cargo == "seller"),
        key=lambda s: s["id"],
    )
    # Números captados = negócios do Pipedrive criados no período com PROSP_LINKEDIN/PROSP_INSTA (ver seller.py).
    ids = [s["id"] for s in sellers]
    por_etiqueta = seller.sellers_por_etiqueta({"linkedin": contas_linkedin, "instagram": contas_instagram})
    historico = seller.linhas_de_negocios(negocios, por_etiqueta)
    linhas = [r for r in historico if p.inicio.isoformat() <= r["data"] <= p.fim.isoformat()]
    valores = [(r["id_user"], r["data"], r["valor"]) for r in historico if r["data"] <= hoje.isoformat()]
    return {
        **seller.montar_resposta_pagina_seller(p, sellers, linhas, metas, hoje),
        "recordes": recordes(valores, ids),
        # Previsão de fechamento do ranking: hoje conta inteiro; mês inteiro = DIAS_MES.
        "dias_uteis": dias_uteis_meta(p.inicio, p.fim, hoje),
        "ote_100": settings.ote_100,
        "avisos": [f"fonte_indisponivel:{t}" for t in tabelas_com_falha()],
    }


FUNIL_EVENTO_ZERADO = {"inscritos": 0, "onboarding_agendado": 0, "onboarding_realizado": 0, "comparecimento": 0, "vendas": 0}


@router.get("/funil-evento")
def get_funil_evento(
    granularidade: str = Query(...),
    periodo: str = Query(...),
    evento: str | None = Query(None),
    _usuario: dict = Depends(exigir_usuario),
) -> dict:
    if evento is not None and not ID_EVENTO_VALIDO.match(evento):
        raise HTTPException(
            status_code=400,
            detail={"erro": {"codigo": "parametro_invalido", "mensagem": "evento inválido"}},
        )
    iniciar_registro_de_falhas()
    p = _resolver_periodo_ou_400(granularidade, periodo)
    ttl = settings.cache_ttl_metricas_segundos
    if evento is None:
        dados = obter_ou_calcular("imersao:proxima", ttl, lambda: buscar_proxima_imersao(datetime.now(TZ_SP)))
    else:
        dados = obter_ou_calcular(f"evento:{evento}", ttl, lambda: buscar_evento(evento))
    funil = dict(FUNIL_EVENTO_ZERADO)
    almocos_pagos = 0
    if dados is not None:
        pipe = dict(funil_evento.ZERADO)
        if dados.data:
            data_evento = funil_evento.data_do_evento_sp(dados.data)
            pipe = obter_ou_calcular(
                f"pipedrive:evento:{dados.id}",
                ttl,
                lambda: funil_evento.buscar_pipedrive_evento(data_evento),
            )
            almocos_pagos = obter_ou_calcular(
                f"pipedrive:almocos:{dados.id}", ttl, lambda: funil_evento.buscar_almocos_pagos(data_evento)
            )
        comparecimento = obter_ou_calcular(
            f"evento:{dados.id}:comparecimento", ttl, lambda: contar_comparecimento(dados.id)
        )
        funil = {**pipe, "comparecimento": comparecimento}
    return {
        "periodo": {"granularidade": p.granularidade, "inicio": p.inicio.isoformat(), "fim": p.fim.isoformat()},
        "avisos": [f"fonte_indisponivel:{t}" for t in tabelas_com_falha()],
        "evento": None
        if dados is None
        else {
            "id": dados.id,
            "titulo": dados.titulo,
            "data": dados.data,
            "total": dados.inscritos,
            "aprovados": dados.aprovados,
            "pendentes": dados.pendentes,
            "rejeitados": dados.rejeitados,
            # Card Almoços pagos: pipeline principal inteiro do Pipedrive pela etiqueta da imersão (ver `funil_evento.buscar_almocos_pagos`).
            "almocos_pagos": almocos_pagos,
        },
        "funil": funil,
    }
