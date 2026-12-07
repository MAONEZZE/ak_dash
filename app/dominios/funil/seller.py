"""Página Seller: Números Captados por seller, lidos do Pipedrive.

Número captado = negócio criado (add_time, dia em SP) com a etiqueta de negócio PROSP_LINKEDIN ou PROSP_INSTA.
Cada etiqueta conta para o seller dono das contas do canal (`contas_funil.id_seller`: LinkedIn → Duda,
Instagram → Lucas). A meta é a do cadastro `metas` (seller, numeros_captados) × dias úteis do período.
"""
from __future__ import annotations

from datetime import date, datetime, time

from app.config import settings
from app.fontes import pipedrive as api
from app.metas import Metas
from app.periodo import TZ_SP, Periodo

# `origin` do negócio no Pipedrive quando veio de importação de planilha.
ORIGEM_IMPORTACAO = "Import"


def buscar_negocios_criados(desde: date) -> list[dict]:
    """Negócios criados a partir de `desde` (SP). Pipedrive fora do ar: [] + aviso 'pipedrive'."""
    inicio = datetime.combine(desde, time.min, tzinfo=TZ_SP)
    return api.ou_vazio(
        lambda: api.negocios_criados_desde(inicio), [], "Pipedrive indisponível — números captados do seller zerados"
    )


def sellers_por_etiqueta(contas_por_canal: dict[str, list[dict]]) -> dict[int, set[int]]:
    """Id da etiqueta de negócio do canal → ids dos sellers donos das contas do canal."""
    etiquetas = {
        "linkedin": settings.pipe_id_etiqueta_negocio_linkedin,
        "instagram": settings.pipe_id_etiqueta_negocio_instagram,
    }
    resultado: dict[int, set[int]] = {}
    for canal, etiqueta in etiquetas.items():
        ids = {int(c["id_seller"]) for c in contas_por_canal.get(canal, []) if c.get("id_seller") is not None}
        if etiqueta is not None and ids:
            resultado.setdefault(etiqueta, set()).update(ids)
    return resultado


def linhas_de_negocios(negocios: list[dict], por_etiqueta: dict[int, set[int]]) -> list[dict]:
    """Linhas no formato de `vw_metricas` (`data` em SP, `id_user`, `metrica`, `valor`=1): uma por negócio e seller.
    Negócio importado (origin "Import") não conta: a importação em massa não é captação do dia."""
    linhas = []
    for n in negocios:
        if not n.get("add_time") or n.get("origin") == ORIGEM_IMPORTACAO:
            continue
        data = datetime.fromisoformat(n["add_time"].replace("Z", "+00:00")).astimezone(TZ_SP).date().isoformat()
        ids: set[int] = set()
        for etiqueta in n.get("label_ids") or []:
            ids |= por_etiqueta.get(etiqueta, set())
        linhas += [{"data": data, "id_user": i, "metrica": "numeros_captados", "valor": 1} for i in sorted(ids)]
    return linhas


def montar_resposta_pagina_seller(
    periodo: Periodo,
    sellers: list[dict],
    linhas: list[dict],
    metas: Metas,
    hoje: date,
) -> dict:
    """`linhas`: formato de `vw_metricas` (`data`, `id_user`, `metrica`, `valor`) dos sellers no período."""
    dia = hoje.isoformat()
    total: dict[int, int] = {}
    do_dia: dict[int, int] = {}
    for r in linhas:
        if r.get("metrica") != "numeros_captados" or r.get("valor") is None:
            continue
        id_user = int(r["id_user"])
        valor = int(r["valor"])
        total[id_user] = total.get(id_user, 0) + valor
        if str(r["data"])[:10] == dia:
            do_dia[id_user] = do_dia.get(id_user, 0) + valor

    return {
        "periodo": {"granularidade": periodo.granularidade, "inicio": periodo.inicio.isoformat(), "fim": periodo.fim.isoformat()},
        "sellers": [
            {
                "id_user": str(s["id"]),
                "nome": s["nome"],
                "imagem_url": s["imagem_url"],
                "numeros_captados": total.get(s["id"], 0),
                "numeros_captados_hoje": do_dia.get(s["id"], 0),
                "meta": metas.somar(periodo.inicio, periodo.fim, [s["id"]], "seller", "numeros_captados"),
            }
            for s in sellers
        ],
    }
