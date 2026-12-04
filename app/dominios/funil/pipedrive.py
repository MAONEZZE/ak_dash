"""Métricas do Pipedrive nos funis LinkedIn, Instagram e SDR. Regras: docs/plans/pipedrive-fonte-de-dados.md."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from typing import Callable

from app.config import settings
from app.dominios.funil.banco import ContaFunil
from app.fontes import pipedrive as api
from app.fontes import supabase
from app.fontes.banco import em_paralelo
from app.periodo import TZ_SP
from app.planilhas import COLUNAS_POR_TABELA

# Métricas que o Pipedrive sobrescreve em cada página de canal (o resto vem da planilha).
METRICAS_POR_CANAL: dict[str, tuple[str, ...]] = {
    "linkedin": ("numeros_captados",),
    "instagram": ("abordagens", "numeros_captados"),
}
# Colunas de metricas_funil_sdr que vêm do Pipedrive.
METRICAS_SDR = ("abordagens", "respondidos", "indicacoes")


@dataclass(frozen=True)
class Fato:
    metrica: str  # numeros_captados | abordagens | respondidos | indicacoes
    canal: str | None  # linkedin | instagram; None em indicacoes
    id_dono: int | None
    id_pessoa: int | None
    data: str  # AAAA-MM-DD no fuso de SP


ORIGENS = ("linkedin", "instagram", "indicacao")


@dataclass(frozen=True)
class FatoOrigem:
    etapa: str  # abordados | respondidos | inscritos
    origem: str  # linkedin | instagram | indicacao
    data: str  # AAAA-MM-DD no fuso de SP


@dataclass(frozen=True)
class DadosPipedrive:
    fatos: list[Fato]
    etiquetas_por_pessoa: dict[int, tuple[int, ...]]
    fatos_origem: list[FatoOrigem] = field(default_factory=list)


VAZIO = DadosPipedrive([], {})


def _data_sp(texto: str | None) -> str | None:
    if not texto:
        return None
    return datetime.fromisoformat(texto.replace("Z", "+00:00")).astimezone(TZ_SP).date().isoformat()


def _no_periodo(d: str | None, inicio: date, fim: date) -> bool:
    return d is not None and inicio.isoformat() <= d <= fim.isoformat()


def contar(criados: list[dict], inicio: date, fim: date) -> list[Fato]:
    """Fatos dos negócios criados no período [inicio, fim] (datas em SP), por add_time: números captados do LinkedIn (etiqueta de negócio) e indicações."""
    fatos: list[Fato] = []
    for n in criados:
        d = _data_sp(n.get("add_time"))
        if not _no_periodo(d, inicio, fim):
            continue
        etiquetas = n.get("label_ids") or []
        dono, pessoa = n.get("owner_id"), n.get("person_id")
        if settings.pipe_id_etiqueta_negocio_linkedin is not None and settings.pipe_id_etiqueta_negocio_linkedin in etiquetas:
            fatos.append(Fato("numeros_captados", "linkedin", dono, pessoa, d))
        if settings.pipe_id_etiqueta_negocio_indicacao is not None and settings.pipe_id_etiqueta_negocio_indicacao in etiquetas:
            fatos.append(Fato("indicacoes", None, dono, pessoa, d))
    return fatos


def _estagios() -> dict[int, tuple[str, str]]:
    """Id do estágio no Pipedrive -> (métrica, canal), só dos configurados."""
    estagios = {
        settings.pipe_id_abordados_pipeline_principal: ("abordagens", "linkedin"),
        settings.pipe_id_respondidos_pipeline_principal: ("respondidos", "linkedin"),
        settings.pipe_id_abordados_pipeline_instagram: ("abordagens", "instagram"),
        settings.pipe_id_respondidos_pipeline_instagram: ("respondidos", "instagram"),
    }
    estagios.pop(None, None)
    return estagios


def contar_entradas(entradas: list[dict], inicio: date, fim: date) -> list[Fato]:
    """Abordagens: cada negócio uma vez, na primeira entrada no período em Abordados ou Respondido do canal.
    Respondidos: cada entrada no período em Respondido (data em SP), mesmo que o negócio já tenha avançado.
    `entradas` vem do histórico gravado pelo WorkerPipedrive."""
    estagios = _estagios()
    fatos: list[Fato] = []
    abordados_vistos: set[tuple[int, str]] = set()
    for e in sorted(entradas, key=lambda e: (e["entrou_em"], e["id_deal"])):
        if e["id_estagio"] not in estagios:
            continue
        d = _data_sp(e["entrou_em"])
        if not _no_periodo(d, inicio, fim):
            continue
        metrica, canal = estagios[e["id_estagio"]]
        if (e["id_deal"], canal) not in abordados_vistos:
            abordados_vistos.add((e["id_deal"], canal))
            fatos.append(Fato("abordagens", canal, e.get("id_dono"), e.get("id_pessoa"), d))
        if metrica == "respondidos":
            fatos.append(Fato("respondidos", canal, e.get("id_dono"), e.get("id_pessoa"), d))
    return fatos


def origens_das_etiquetas(etiquetas: tuple[int, ...]) -> list[str]:
    """Origens do negócio pelas etiquetas PROSP_LINKEDIN, PROSP_INSTA e INDICAÇÃO, na ordem de ORIGENS."""
    ids = {
        "linkedin": settings.pipe_id_etiqueta_negocio_linkedin,
        "instagram": settings.pipe_id_etiqueta_negocio_instagram,
        "indicacao": settings.pipe_id_etiqueta_negocio_indicacao,
    }
    return [o for o in ORIGENS if ids[o] is not None and ids[o] in etiquetas]


def contar_entradas_por_origem(entradas: list[dict], etiquetas_dos_negocios: dict[int, tuple[int, ...]], inicio: date, fim: date) -> list[FatoOrigem]:
    """Abordados (cada negócio uma vez por origem), respondidos e inscritos por origem do negócio, na data em que entrou no estágio (SP). `entradas` vem do histórico gravado pelo WorkerPipedrive."""
    abordagem = {
        e
        for e in (
            settings.pipe_id_abordados_pipeline_principal,
            settings.pipe_id_respondidos_pipeline_principal,
            settings.pipe_id_abordados_pipeline_instagram,
            settings.pipe_id_respondidos_pipeline_instagram,
        )
        if e is not None
    }
    respondido = {e for e in (settings.pipe_id_respondidos_pipeline_principal, settings.pipe_id_respondidos_pipeline_instagram) if e is not None}
    inscrito = settings.pipe_id_inscrito_pipeline_principal
    fatos: list[FatoOrigem] = []
    abordados_vistos: set[tuple[int, str]] = set()
    for e in sorted(entradas, key=lambda e: (e["entrou_em"], e["id_deal"])):
        d = _data_sp(e["entrou_em"])
        if not _no_periodo(d, inicio, fim):
            continue
        for origem in origens_das_etiquetas(etiquetas_dos_negocios.get(e["id_deal"], ())):
            if e["id_estagio"] in abordagem and (e["id_deal"], origem) not in abordados_vistos:
                abordados_vistos.add((e["id_deal"], origem))
                fatos.append(FatoOrigem("abordados", origem, d))
            if e["id_estagio"] in respondido:
                fatos.append(FatoOrigem("respondidos", origem, d))
            if e["id_estagio"] == inscrito:
                fatos.append(FatoOrigem("inscritos", origem, d))
    return fatos


def contar_oportunidades_instagram(entradas: list[dict], etiquetas_dos_negocios: dict[int, tuple[int, ...]], inicio: date, fim: date) -> list[Fato]:
    """Números captados do Instagram: negócios que entraram no período (data em SP) na Oportunidade feita do pipeline principal e têm a etiqueta de negócio PROSP_INSTA. `entradas` vem do histórico do WorkerPipedrive."""
    estagio = settings.pipe_id_oportunidades_pipeline_principal
    etiqueta = settings.pipe_id_etiqueta_negocio_instagram
    if estagio is None or etiqueta is None:
        return []
    fatos: list[Fato] = []
    for e in sorted(entradas, key=lambda e: (e["entrou_em"], e["id_deal"])):
        if e["id_estagio"] != estagio:
            continue
        d = _data_sp(e["entrou_em"])
        if not _no_periodo(d, inicio, fim) or etiqueta not in etiquetas_dos_negocios.get(e["id_deal"], ()):
            continue
        fatos.append(Fato("numeros_captados", "instagram", e.get("id_dono"), e.get("id_pessoa"), d))
    return fatos


def _buscar(inicio: date, fim: date) -> DadosPipedrive:
    desde = datetime.combine(inicio, time.min, tzinfo=TZ_SP)
    ate = datetime.combine(fim + timedelta(days=1), time.min, tzinfo=TZ_SP)
    oportunidade = settings.pipe_id_oportunidades_pipeline_principal
    inscrito = settings.pipe_id_inscrito_pipeline_principal
    estagios = sorted({*_estagios(), *([oportunidade] if oportunidade is not None else []), *([inscrito] if inscrito is not None else [])})
    criados, entradas = em_paralelo(
        lambda: api.negocios_criados_desde(desde),
        lambda: supabase.ler_entradas_estagio(estagios, desde, ate) if estagios else [],
    )
    ids_negocios = sorted({e["id_deal"] for e in entradas})
    etiquetas_negocios = api.etiquetas_dos_negocios(ids_negocios) if ids_negocios else {}
    fatos = (
        contar(criados, inicio, fim)
        + contar_entradas(entradas, inicio, fim)
        + contar_oportunidades_instagram(entradas, etiquetas_negocios, inicio, fim)
    )
    # Só as métricas que vão para a conta (METRICAS_POR_CANAL) precisam da etiqueta da pessoa.
    etiquetas = api.etiquetas_das_pessoas(
        [f.id_pessoa for f in fatos if f.id_pessoa is not None and f.metrica in METRICAS_POR_CANAL.get(f.canal, ())]
    )
    return DadosPipedrive(fatos, etiquetas, contar_entradas_por_origem(entradas, etiquetas_negocios, inicio, fim))


def buscar_pipedrive(inicio: date, fim: date) -> DadosPipedrive:
    """Tudo que os funis precisam do Pipedrive para [inicio, fim]. Pipedrive fora do ar ou sem configuração: VAZIO + falha 'pipedrive' registrada (aviso na tela, sem cache)."""
    return api.ou_vazio(lambda: _buscar(inicio, fim), VAZIO, "Pipedrive indisponível — métricas do Pipedrive zeradas")


def aplicar_em_contas(
    contas: list[ContaFunil], dados: DadosPipedrive, canal: str, inicio: date, etiqueta_da_conta: Callable[[str], int | None]
) -> tuple[list[ContaFunil], dict[str, int]]:
    """Troca as métricas do Pipedrive do canal em cada conta (soma e série) e devolve o que não tem conta em `sem_conta` (só dias a partir de `inicio`). Não altera `contas`."""
    colunas = COLUNAS_POR_TABELA["metricas_contas"]
    metricas = METRICAS_POR_CANAL[canal]
    zerar = {m: 0 for m in metricas}

    somas = {c.id_conta: {**c.metricas, **zerar} for c in contas}
    series = {c.id_conta: {d["data"]: {**d["metricas"], **zerar} for d in c.serie} for c in contas}
    sem_conta = {k: 0 for k in colunas}
    etiquetas = [(c.id_conta, etiqueta_da_conta(c.nome)) for c in contas]

    for f in dados.fatos:
        if f.canal != canal or f.metrica not in metricas:
            continue
        da_pessoa = dados.etiquetas_por_pessoa.get(f.id_pessoa, ())
        conta = next((i for i, e in etiquetas if e is not None and e in da_pessoa), None)
        no_periodo = f.data >= inicio.isoformat()
        if conta is None:
            if no_periodo:
                sem_conta[f.metrica] += 1
            continue
        series[conta].setdefault(f.data, {k: 0 for k in colunas})[f.metrica] += 1
        if no_periodo:
            somas[conta][f.metrica] += 1

    return (
        [
            replace(c, metricas=somas[c.id_conta], serie=[{"data": d, "metricas": series[c.id_conta][d]} for d in sorted(series[c.id_conta])])
            for c in contas
        ],
        sem_conta,
    )


def linhas_sdr(dados: DadosPipedrive, id_dash_por_dono: dict[int, int]) -> list[dict]:
    """Linhas no formato de metricas_funil_sdr (id_user, data + METRICAS_SDR), uma por SDR e dia, só de donos em `id_dash_por_dono`."""
    linhas: dict[tuple[str, int], dict] = {}
    for f in dados.fatos:
        if f.metrica in METRICAS_SDR and f.id_dono in id_dash_por_dono:
            id_user = id_dash_por_dono[f.id_dono]
            linha = linhas.setdefault((f.data, id_user), {"id_user": id_user, "data": f.data, **{m: 0 for m in METRICAS_SDR}})
            linha[f.metrica] += 1
    return [linhas[k] for k in sorted(linhas)]


ETAPAS_FUNIL_SDR = ("numeros_captados", "indicacoes", "oportunidades", "abordados", "respondidos", "inscritos")


def funis_por_origem(dados: DadosPipedrive, inicio: date, captados_instagram: int) -> dict[str, dict[str, int]]:
    """Funil SDR por origem (etiqueta do negócio), só dias a partir de `inicio`. Oportunidades = números captados
    + indicações (Indicação). Números captados: LinkedIn pela regra da página de canal; Instagram = `captados_instagram`
    (a fonte do ranking de seller). Inscritos: entradas no estágio Inscrito no período (filtro de data, não o evento). Geral = soma simples das 3 origens."""
    funis = {o: {e: 0 for e in ETAPAS_FUNIL_SDR} for o in ORIGENS}
    desde = inicio.isoformat()
    for f in dados.fatos:
        if f.data < desde:
            continue
        if f.metrica == "numeros_captados" and f.canal == "linkedin":
            funis["linkedin"]["numeros_captados"] += 1
        elif f.metrica == "indicacoes":
            funis["indicacao"]["indicacoes"] += 1
    funis["instagram"]["numeros_captados"] = captados_instagram
    for fo in dados.fatos_origem:
        if fo.data >= desde:
            funis[fo.origem][fo.etapa] += 1
    for funil in funis.values():
        funil["oportunidades"] = funil["numeros_captados"] + funil["indicacoes"]
    geral = {e: sum(funil[e] for funil in funis.values()) for e in ETAPAS_FUNIL_SDR}
    return {"geral": geral, **funis}
