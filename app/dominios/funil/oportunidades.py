"""Página SDR, 2ª página do card do ranking: oportunidades novas do dia (LinkedIn e Instagram) no Pipedrive.

Oportunidade nova = negócio criado hoje (add_time, dia em SP) com a etiqueta de negócio PROSP_LINKEDIN ou
PROSP_INSTA — a mesma regra dos números captados da /seller. Importação de planilha (origin "Import") não conta.
O temporizador de 5 minutos de cada linha corre no front, a partir de `criado_em`.
"""
from __future__ import annotations

from datetime import date, datetime, time

from app.dominios.funil.pipedrive import origens_das_etiquetas
from app.dominios.funil.seller import ORIGEM_IMPORTACAO
from app.fontes import pipedrive as api
from app.periodo import TZ_SP

ORIGENS_OPORTUNIDADE = ("linkedin", "instagram")


def _momento(texto: str) -> datetime:
    return datetime.fromisoformat(texto.replace("Z", "+00:00"))


def _telefone(pessoa: dict | None) -> str | None:
    """Telefone principal da pessoa; sem principal, o primeiro preenchido."""
    telefones = [t for t in (pessoa or {}).get("phones") or [] if (t.get("value") or "").strip()]
    if not telefones:
        return None
    principal = next((t for t in telefones if t.get("primary")), telefones[0])
    return principal["value"].strip()


def montar_oportunidades(negocios: list[dict], pessoas: dict[int, dict], hoje: date) -> list[dict]:
    """Oportunidades do dia `hoje` (SP), da mais nova para a mais antiga."""
    resultado = []
    for n in negocios:
        if not n.get("add_time") or n.get("origin") == ORIGEM_IMPORTACAO:
            continue
        criado = _momento(n["add_time"])
        if criado.astimezone(TZ_SP).date() != hoje:
            continue
        origem = next((o for o in origens_das_etiquetas(tuple(n.get("label_ids") or [])) if o in ORIGENS_OPORTUNIDADE), None)
        if origem is None:
            continue
        pessoa = pessoas.get(n["person_id"]) if n.get("person_id") is not None else None
        resultado.append(
            {
                "id": str(n["id"]),
                "nome": (pessoa or {}).get("name") or n.get("title") or "Sem nome",
                "telefone": _telefone(pessoa),
                "origem": origem,
                "criado_em": criado.astimezone(TZ_SP).isoformat(),
            }
        )
    return sorted(resultado, key=lambda o: o["criado_em"], reverse=True)


def _buscar(hoje: date) -> list[dict]:
    negocios = api.negocios_criados_desde(datetime.combine(hoje, time.min, tzinfo=TZ_SP))
    ids_pessoas = [n["person_id"] for n in negocios if n.get("person_id") is not None]
    pessoas = api.pessoas_por_id(ids_pessoas) if ids_pessoas else {}
    return montar_oportunidades(negocios, pessoas, hoje)


def buscar_oportunidades_do_dia(hoje: date) -> list[dict]:
    """Pipedrive fora do ar ou sem configuração: [] + falha 'pipedrive' registrada (aviso na tela, sem cache)."""
    return api.ou_vazio(lambda: _buscar(hoje), [], "Pipedrive indisponível — oportunidades do dia da /sdr vazias")
