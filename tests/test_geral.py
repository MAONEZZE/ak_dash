from __future__ import annotations

from datetime import date

from app.dominios.comercial.banco import TotaisCargo
from app.dominios.geral.banco import EventoInscricoes, Faturamento
from app.dominios.geral.calculo import montar_resposta_geral
from app.dominios.pessoas.banco import Pessoa
from app.metas import Metas
from app.periodo import Periodo

# Metas são de PESSOA e de CARGO (dash2.metas): a chave de `Metas` é
# (id_user, cargo, métrica) e o valor é a meta diária atual. Os ids abaixo são os das pessoas dos cenários —
# NATHAN e JONATHAN são SDRs, JACOB é closer, como no ambiente real.
NATHAN, JONATHAN, JACOB = 9, 2, 1


def _totais(realizado: dict) -> TotaisCargo:
    return TotaisCargo(realizado=realizado, dias_com_lancamento={}, serie_diaria={}, contas_por_pessoa={}, linhas_cargo_cruzado=0)


def _faturamento_vazio() -> Faturamento:
    vazio = {"faturamento": None, "liquidado": None, "inscritos": None, "aprovados": None}
    return Faturamento(empresa=dict(vazio), por_pessoa={})


# Setembro/2026 (mês completo) capado em 14/09 — o mesmo par que
# `app/dominios/geral/rotas.py` monta pra "mes atual" com hoje=14/09.
def _periodo_metas():
    return Periodo("mes", date(2026, 9, 1), date(2026, 9, 30))


def _periodo_saida():
    return Periodo("mes", date(2026, 9, 1), date(2026, 9, 14))


def _montar(**kwargs):
    # Sob granularidade Mês (o caso da maioria dos cenários) os dois faturamentos
    # são o mesmo objeto — quem separa os dois é `rotas.py`.
    kwargs.setdefault("faturamento_mes", kwargs.get("faturamento"))
    return montar_resposta_geral(
        periodo_metas=kwargs.pop("periodo_metas", _periodo_metas()),
        periodo_saida=kwargs.pop("periodo_saida", _periodo_saida()),
        hoje=kwargs.pop("hoje", date(2026, 9, 14)),
        **kwargs,
    )


def test_sem_metas_cadastradas_cards_claros_mostram_realizado_e_meta_none():
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 312}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    card_ligacoes = next(c for c in resposta["cards"] if c["metrica"] == "ligacoes_realizadas")
    assert card_ligacoes["realizado"] == 312
    assert card_ligacoes["meta"] is None
    assert card_ligacoes["pct"] is None
    assert "metas_nao_cadastradas" in resposta["avisos"]


def test_periodo_de_saida_e_o_capado_nao_o_mes_inteiro():
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    assert resposta["periodo"] == {"granularidade": "mes", "inicio": "2026-09-01", "fim": "2026-09-14"}


def test_cards_escuros_none_quando_metricas_faturamento_vazia():
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    card_faturamento = next(c for c in resposta["cards"] if c["metrica"] == "faturamento")
    assert card_faturamento["escuro"] is True
    assert card_faturamento["realizado"] is None
    assert card_faturamento["meta"] is None


def test_cards_escuros_nunca_tem_meta_mesmo_com_metas_do_time_cadastradas():
    # Faturamento/Liquidado (Geral) mostram só o valor puro do período — a
    # composição que somava meta de closer pro Liquidado foi removida, então
    # nem cadastrando meta pra todo o time ela deve reaparecer no card.
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    metas = Metas({(JACOB, "closer", "liquidado"): 1000})
    faturamento = Faturamento(empresa={"faturamento": 500000.0, "liquidado": 90000.0, "inscritos": None, "aprovados": None}, por_pessoa={})
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=closer,
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=metas, faturamento=faturamento, eventos=[],
    )
    card_faturamento = next(c for c in resposta["cards"] if c["metrica"] == "faturamento")
    card_liquidado = next(c for c in resposta["cards"] if c["metrica"] == "liquidado")
    assert card_faturamento["realizado"] == 500000.0
    assert card_faturamento["meta"] is None
    assert card_faturamento["pct"] is None
    assert card_liquidado["realizado"] == 90000.0
    assert card_liquidado["meta"] is None
    assert card_liquidado["pct"] is None
    assert card_liquidado["pct_ritmo"] is None


def test_pontuacao_e_realizado_vezes_peso_mesmo_sem_meta():
    # Pontuação = realizado × peso do cargo, com ou sem meta (312 ligações × 10).
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    metas = Metas({(NATHAN, "sdr", "ligacoes_realizadas"): 400})
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 312}), totais_closer=_totais({}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    assert resposta["pessoas"][0]["pontuacao"] == 312 * 10
    assert resposta["pessoas"][0]["posicao"] is not None


def test_cada_pessoa_da_tabela_e_cobrada_pela_meta_dela():
    # Antes a meta era do cargo e a tabela mostrava o mesmo número pros dois.
    a = Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")
    b = Pessoa(id="2", nome="Jonathan", cargo="sdr", email="j@x.com")
    metas = Metas({  # diárias × 20 dias úteis de set/2026
        (NATHAN, "sdr", "ligacoes_realizadas"): 20,
        (JONATHAN, "sdr", "ligacoes_realizadas"): 30,
    })
    resposta = _montar(
        pessoas_sdr=[a, b], pessoas_closer=[],
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 500, (2, "ligacoes_realizadas"): 100}), totais_closer=_totais({}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    por_id = {p["id_user"]: p for p in resposta["pessoas"]}
    meta_nathan = next(m for m in por_id[9]["metricas"] if m["metrica"] == "ligacoes_realizadas")
    meta_jonathan = next(m for m in por_id[2]["metricas"] if m["metrica"] == "ligacoes_realizadas")
    assert meta_nathan["meta"] == 400
    assert meta_jonathan["meta"] == 600


def test_pessoa_sem_meta_propria_fica_com_meta_none_sem_erro():
    # Quem não tem linha em dash.user_metas não herda a do colega de cargo.
    sdr = [
        Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com"),
        Pessoa(id="2", nome="Jonathan", cargo="sdr", email="j@x.com"),
    ]
    metas = Metas({(NATHAN, "sdr", "ligacoes_realizadas"): 400})
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 312, (2, "ligacoes_realizadas"): 10}), totais_closer=_totais({}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    por_id = {p["id_user"]: p for p in resposta["pessoas"]}
    metrica = next(m for m in por_id[2]["metricas"] if m["metrica"] == "ligacoes_realizadas")
    assert metrica["meta"] is None


def test_rotulo_distingue_pessoas_com_mesmo_nome():
    sdr = [Pessoa(id="2", nome="Jonathan", cargo="sdr", email="j.sdr@x.com")]
    closer = [Pessoa(id="10", nome="Jonathan", cargo="closer", email="j.closer@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    por_id = {p["id_user"]: p["rotulo"] for p in resposta["pessoas"]}
    assert por_id[2] == "Jonathan (SDR)"
    assert por_id[10] == "Jonathan (Closer)"


def test_rotulo_sem_colisao_e_so_o_nome():
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    assert resposta["pessoas"][0]["rotulo"] == "Nathan"


def test_pessoas_sdr_vem_antes_dos_closers():
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    cargos = [p["cargo"] for p in resposta["pessoas"]]
    assert cargos == ["sdr", "closer"]


def test_dias_uteis_decorridos_e_total_refletem_mes_parcial():
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    # Setembro/2026: dia 1 é terça. Até 14/09 (segunda) são 10 dias úteis; o mês inteiro tem 20.
    assert resposta["dias_uteis"]["decorridos"] == 10
    assert resposta["dias_uteis"]["total"] == 20


def test_meta_usa_o_mes_inteiro_mesmo_com_periodo_de_saida_capado():
    # Meta cheia do mês (decisão de produto) não diminui só porque o mês
    # ainda não terminou — usa periodo_metas (mês inteiro), não periodo_saida.
    # Card da empresa = soma das metas do time: um SDR só, 20/dia × 20.
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    metas = Metas({(NATHAN, "sdr", "ligacoes_realizadas"): 20})
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 312}), totais_closer=_totais({}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "ligacoes_realizadas")
    assert card["meta"] == 400


def test_dias_uteis_com_granularidade_dia():
    # "dia" — periodo_metas e periodo_saida são o mesmo único dia (14/09, segunda).
    periodo = Periodo("dia", date(2026, 9, 14), date(2026, 9, 14))
    resposta = _montar(
        periodo_metas=periodo, periodo_saida=periodo,
        pessoas_sdr=[], pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    assert resposta["periodo"]["granularidade"] == "dia"
    assert resposta["dias_uteis"] == {"decorridos": 1, "total": 1}


def test_mes_com_23_dias_uteis_reais_usa_dias_mes_nos_dias_e_na_meta():
    dezembro = Periodo("mes", date(2026, 12, 1), date(2026, 12, 31))
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    metas = Metas({(NATHAN, "sdr", "ligacoes_realizadas"): 20})
    resposta = _montar(
        periodo_metas=dezembro, periodo_saida=dezembro, hoje=date(2026, 12, 31),
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 100}), totais_closer=_totais({}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    assert resposta["dias_uteis"] == {"decorridos": 20, "total": 20}
    card = next(c for c in resposta["cards"] if c["metrica"] == "ligacoes_realizadas")
    assert card["meta"] == 400


def test_inscritos_e_aprovados_nao_sao_mais_card_de_periodo():
    # Viraram `eventos` (próximos eventos girando no card); um valor em
    # `metricas_faturamento` com essas chaves não pode ressuscitar o card.
    faturamento = Faturamento(empresa={"faturamento": None, "liquidado": None, "inscritos": 1, "aprovados": 1}, por_pessoa={})
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=faturamento, eventos=[],
    )
    metricas = {c["metrica"] for c in resposta["cards"]}
    assert "inscritos" not in metricas
    assert "aprovados" not in metricas


def test_eventos_saem_na_resposta_na_ordem_recebida():
    eventos = [
        EventoInscricoes(id="a", titulo="Imersão", data="2026-09-20T19:00:00", capacidade=50, inscritos=31, aprovados=12),
        EventoInscricoes(id="b", titulo="Workshop", data="2026-09-27T09:00:00", capacidade=None, inscritos=4, aprovados=0),
    ]
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=eventos,
    )
    assert resposta["eventos"] == [
        {"id": "a", "titulo": "Imersão", "data": "2026-09-20T19:00:00", "capacidade": 50, "inscritos": 31, "aprovados": 12, "pendentes": 0, "rejeitados": 0},
        {"id": "b", "titulo": "Workshop", "data": "2026-09-27T09:00:00", "capacidade": None, "inscritos": 4, "aprovados": 0, "pendentes": 0, "rejeitados": 0},
    ]


def test_sem_confraria_no_mes_a_lista_sai_vazia_sem_derrubar_o_resto():
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    assert resposta["eventos"] == []
    assert len(resposta["cards"]) == 6


def test_card_reunioes_agendadas_soma_sdr_e_closer():
    # Meta de 4/dia é das 7 pessoas (3 SDR + 4 Closer), então o realizado do
    # card da empresa tem que somar os dois cargos — não só os closers.
    sdr = [Pessoa(id="2", nome="Jonathan", cargo="sdr", email="jo@x.com")]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({(2, "reunioes_agendadas"): 6}),
        totais_closer=_totais({(1, "reunioes_agendadas"): 9}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "reunioes_agendadas")
    assert card["realizado"] == 15


def test_closer_pontua_sem_liquidado_cadastrado():
    # Venda sem closer atribuído: liquidado volta None pro closer. Isso não pode zerar a pontuação — senão o pódio de
    # Closer nunca aparece, que era o sintoma relatado.
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    # Diárias: 4 reuniões realizadas/dia (88 no mês) e 15 indicações/dia (330).
    metas = Metas({
        (JACOB, "closer", "reunioes_realizadas"): 4,
        (JACOB, "closer", "indicacoes"): 15,
    })
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=closer,
        totais_sdr=_totais({}),
        totais_closer=_totais({(1, "reunioes_realizadas"): 44, (1, "indicacoes"): 165}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    pessoa = resposta["pessoas"][0]
    assert pessoa["pontuacao"] == 44 * 15 + 165 * 5
    assert pessoa["posicao"] == 1
    # Liquidado continua na tabela, em branco — só não pontua. Reuniões
    # agendadas tomou o lugar da antiga coluna Aprovados.
    assert [m["metrica"] for m in pessoa["metricas"]] == [
        "reunioes_realizadas", "liquidado", "reunioes_agendadas", "indicacoes", "inscricoes_realizadas",
    ]


def test_closer_sem_nenhuma_meta_continua_pontuando_por_quantidade():
    # A pontuação não exige meta cadastrada: 44 reuniões realizadas × 15.
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=closer,
        totais_sdr=_totais({}), totais_closer=_totais({(1, "reunioes_realizadas"): 44}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    assert resposta["pessoas"][0]["pontuacao"] == 44 * 15
    assert resposta["pessoas"][0]["posicao"] is not None


def test_varios_closers_sem_meta_aparecem_todos_no_ranking_por_quantidade():
    # Reproduz o cenário real relatado: nenhum closer com meta cadastrada, e
    # mesmo assim todos aparecem no pódio, ranqueados pela quantidade bruta.
    closers = [
        Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com"),
        Pessoa(id="3", nome="Alex", cargo="closer", email="al@x.com"),
        Pessoa(id="10", nome="Jonathan", cargo="closer", email="jo@x.com"),
    ]
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=closers,
        totais_sdr=_totais({}),
        totais_closer=_totais({
            (1, "reunioes_realizadas"): 44,
            (3, "reunioes_realizadas"): 20,
            (10, "reunioes_realizadas"): 8,
        }),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    posicoes = {p["id_user"]: p["posicao"] for p in resposta["pessoas"]}
    assert None not in posicoes.values()
    assert len(set(posicoes.values())) == 3
    assert posicoes[1] == 1  # Jacob (44) na frente
    assert posicoes[3] == 2  # Alex (20)
    assert posicoes[10] == 3  # Jonathan (8)


def test_meta_do_card_da_empresa_e_a_soma_das_metas_do_time():
    # Reuniões agendadas: 4/dia + 6/dia (SDRs) + 4/dia (Closer) = 14/dia ->
    # 280 no mês (20 dias úteis). `dash.metricas_metas` não guarda linha de
    # empresa; o número acompanha o time sozinho — e agora respeita quem tem
    # meta maior, em vez de multiplicar uma média pelo tamanho do time.
    sdr = [
        Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com"),
        Pessoa(id="2", nome="Jonathan", cargo="sdr", email="j@x.com"),
    ]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    metas = Metas({
        (NATHAN, "sdr", "reunioes_agendadas"): 4,
        (JONATHAN, "sdr", "reunioes_agendadas"): 6,
        (JACOB, "closer", "reunioes_agendadas"): 4,
    })
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "reunioes_agendadas")
    assert card["meta"] == (4 + 6 + 4) * 20


def test_card_com_meta_so_de_parte_do_time_usa_a_meta_de_quem_tem():
    # Só o Closer tem meta de reuniões agendadas: a meta do card é a dele
    # (decisão do usuário, 2026-10-05 — antes o card ficava sem meta).
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    metas = Metas({(JACOB, "closer", "reunioes_agendadas"): 4})
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "reunioes_agendadas")
    assert card["meta"] == 4 * 20


def test_oportunidade_junta_indicacoes_do_sdr_e_do_closer():
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    metas = Metas({
        (NATHAN, "sdr", "indicacoes"): 4,
        (JACOB, "closer", "indicacoes"): 10,
    })
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({(9, "indicacoes"): 3}),
        totais_closer=_totais({(1, "indicacoes"): 5}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "oportunidade")
    assert card["realizado"] == 8
    assert card["meta"] == (4 * 20) + (10 * 20)


def test_cards_escuros_saem_do_faturamento_do_mes_nao_do_periodo_pedido():
    """Sob Dia/Semana/Ano os dois cards escuros mostram o mês corrente — as
    coluna Liquidado da tabela é que segue o recorte pedido."""
    do_dia = Faturamento(
        empresa={"faturamento": 12_000.0, "liquidado": 3_000.0, "inscritos": None, "aprovados": None},
        por_pessoa={JACOB: {"liquidado": 3_000.0}},
    )
    do_mes = Faturamento(
        empresa={"faturamento": 500_000.0, "liquidado": 90_000.0, "inscritos": None, "aprovados": None},
        por_pessoa={},
    )
    resposta = _montar(
        periodo_metas=Periodo("dia", date(2026, 9, 14), date(2026, 9, 14)),
        periodo_saida=Periodo("dia", date(2026, 9, 14), date(2026, 9, 14)),
        pessoas_sdr=[], pessoas_closer=[Pessoa(id="1", nome="Jacob", cargo="closer", email="j@x.com")],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=do_dia, faturamento_mes=do_mes, eventos=[],
    )

    escuros = {c["metrica"]: c["realizado"] for c in resposta["cards"] if c["escuro"]}
    assert escuros == {"faturamento": 500_000.0, "liquidado": 90_000.0}

    jacob = next(p for p in resposta["pessoas"] if p["id_user"] == JACOB)
    liquidado = next(m for m in jacob["metricas"] if m["metrica"] == "liquidado")
    assert liquidado["realizado"] == 3_000.0


def test_reuniao_agendada_pontua_no_podio_de_sdr_e_de_closer():
    # Caso real de 24/09 no filtro Dia: a única atividade lançada era reunião
    # agendada e o pódio inteiro ficava em 0. No closer ela pontua mesmo não
    # sendo coluna da tabela dele.
    sdr = [
        Pessoa(id="2", nome="Jennifer", cargo="sdr", email="je@x.com"),
        Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com"),
    ]
    closer = [
        Pessoa(id="1", nome="Thalyson", cargo="closer", email="t@x.com"),
        Pessoa(id="3", nome="Jacob", cargo="closer", email="ja@x.com"),
    ]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({(2, "reunioes_agendadas"): 5, (9, "reunioes_agendadas"): 3}),
        totais_closer=_totais({(1, "reunioes_agendadas"): 1}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    por_nome = {p["nome"]: p for p in resposta["pessoas"]}
    assert (por_nome["Jennifer"]["pontuacao"], por_nome["Jennifer"]["posicao"]) == (35, 1)
    assert (por_nome["Nathan"]["pontuacao"], por_nome["Nathan"]["posicao"]) == (21, 2)
    # Ranking por cargo: Thalyson é 1º entre closers, mesmo com menos pontos que os SDRs.
    assert (por_nome["Thalyson"]["pontuacao"], por_nome["Thalyson"]["posicao"]) == (5, 1)
    assert (por_nome["Jacob"]["pontuacao"], por_nome["Jacob"]["posicao"]) == (0, 2)
    reunioes = next(m for m in por_nome["Thalyson"]["metricas"] if m["metrica"] == "reunioes_agendadas")
    assert reunioes["realizado"] == 1


def test_ordem_dos_cards():
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=[],
        totais_sdr=_totais({}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    assert [c["metrica"] for c in resposta["cards"]] == [
        "faturamento", "liquidado",
        "reunioes_agendadas", "ligacoes_realizadas", "inscricoes_realizadas", "oportunidade",
    ]
    nomes = {c["metrica"]: c["nome_exibicao"] for c in resposta["cards"]}
    assert nomes["inscricoes_realizadas"] == "Inscrições Realizadas"


def test_card_inscricoes_realizadas_soma_sdr_e_closer():
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({(9, "inscricoes_realizadas"): 2}),
        totais_closer=_totais({(1, "inscricoes_realizadas"): 5}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "inscricoes_realizadas")
    assert card["realizado"] == 7


def test_card_de_dois_cargos_usa_a_meta_de_quem_tem_mesmo_com_um_cargo_sem_meta():
    # Decisão do usuário (2026-10-05): o card só fica sem meta se ninguém tiver
    # meta. Aqui só o SDR tem meta de inscrições; os closers entram no realizado.
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({(9, "inscricoes_realizadas"): 2}),
        totais_closer=_totais({(1, "inscricoes_realizadas"): 5}),
        metas=Metas({(9, "sdr", "inscricoes_realizadas"): 4}),
        faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "inscricoes_realizadas")
    assert card["realizado"] == 7
    assert card["meta"] == 4 * 20


def test_colunas_do_sdr_na_tabela():
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 12, (9, "inscricoes_realizadas"): 3}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    metricas = {m["metrica"]: m["realizado"] for m in resposta["pessoas"][0]["metricas"]}
    assert list(metricas) == [
        "ligacoes_realizadas", "reunioes_agendadas", "indicacoes", "inscricoes_realizadas",
    ]
    assert metricas["ligacoes_realizadas"] == 12
    assert metricas["inscricoes_realizadas"] == 3


def test_closer_mostra_inscricoes_realizadas_na_tabela():
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    resposta = _montar(
        pessoas_sdr=[], pessoas_closer=closer,
        totais_sdr=_totais({}), totais_closer=_totais({(1, "inscricoes_realizadas"): 4}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    metrica = next(m for m in resposta["pessoas"][0]["metricas"] if m["metrica"] == "inscricoes_realizadas")
    assert metrica["realizado"] == 4


def test_oportunidade_soma_indicacoes_e_inscricoes_do_sdr_e_do_closer():
    # Ligações do SDR (4 realizadas, meta 1/dia) ficam de fora do card.
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    metas = Metas({
        (NATHAN, "sdr", "ligacoes_realizadas"): 1,
        (NATHAN, "sdr", "indicacoes"): 2,
        (JACOB, "closer", "inscricoes_realizadas"): 3,
    })
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 4, (9, "indicacoes"): 1, (9, "inscricoes_realizadas"): 2}),
        totais_closer=_totais({(1, "indicacoes"): 3, (1, "inscricoes_realizadas"): 5, (1, "reunioes_agendadas"): 99}),
        metas=metas, faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "oportunidade")
    assert card["realizado"] == 1 + 2 + 3 + 5
    assert card["meta"] == (2 + 3) * 20


def test_card_ligacoes_realizadas_soma_sdr_e_closer():
    sdr = [Pessoa(id="9", nome="Nathan", cargo="sdr", email="n@x.com")]
    closer = [Pessoa(id="1", nome="Jacob", cargo="closer", email="ja@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=closer,
        totais_sdr=_totais({(9, "ligacoes_realizadas"): 7}),
        totais_closer=_totais({(1, "ligacoes_realizadas"): 3}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "ligacoes_realizadas")
    assert card["realizado"] == 10


def test_termometro_e_o_liquidado_do_mes_contra_meta_fixa():
    from app.dominios.geral.calculo import montar_termometro

    mes = Faturamento(
        empresa={"faturamento": 152_000.0, "liquidado": 40_000.0, "inscritos": None, "aprovados": None},
        por_pessoa={},
    )
    assert montar_termometro(mes, _periodo_metas()) == {"realizado": 40_000.0, "meta": 380_000}


def test_termometro_no_ano_tem_meta_de_12_meses():
    from app.dominios.geral.calculo import montar_termometro

    ano = Periodo("ano", date(2026, 1, 1), date(2026, 12, 31))
    assert montar_termometro(_faturamento_vazio(), ano)["meta"] == 12 * 380_000


def test_termometro_sem_venda_no_mes_fica_em_zero():
    from app.dominios.geral.calculo import montar_termometro

    assert montar_termometro(_faturamento_vazio(), _periodo_metas())["realizado"] == 0


def test_oportunidade_nao_soma_numeros_captados_do_sdr():
    sdr = [Pessoa(id="4", nome="Jennifer", cargo="sdr", email="j@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({(4, "numeros_captados"): 100, (4, "indicacoes"): 2}), totais_closer=_totais({}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    card = next(c for c in resposta["cards"] if c["metrica"] == "oportunidade")
    assert card["realizado"] == 2
    metricas = [m["metrica"] for m in resposta["pessoas"][0]["metricas"]]
    assert metricas == ["ligacoes_realizadas", "reunioes_agendadas", "indicacoes", "inscricoes_realizadas"]


def test_sellers_tem_ranking_proprio_com_indicacao_valendo_5():
    sellers = [
        Pessoa(id="20", nome="Ana", cargo="seller", email="a@x.com"),
        Pessoa(id="21", nome="Bia", cargo="seller", email="b@x.com"),
    ]
    sdr = [Pessoa(id="4", nome="Jennifer", cargo="sdr", email="j@x.com")]
    resposta = _montar(
        pessoas_sdr=sdr, pessoas_closer=[],
        totais_sdr=_totais({(4, "indicacoes"): 100}), totais_closer=_totais({}),
        pessoas_seller=sellers,
        totais_seller=_totais({(20, "indicacoes"): 2, (20, "fups"): 3, (21, "numeros_captados"): 20}),
        metas=Metas({}), faturamento=_faturamento_vazio(), eventos=[],
    )
    por_nome = {p["nome"]: p for p in resposta["pessoas"]}
    assert (por_nome["Bia"]["cargo"], por_nome["Bia"]["pontuacao"], por_nome["Bia"]["posicao"]) == ("seller", 20, 1)
    assert (por_nome["Ana"]["pontuacao"], por_nome["Ana"]["posicao"]) == (13, 2)
    assert por_nome["Jennifer"]["posicao"] == 1
    assert [m["metrica"] for m in por_nome["Ana"]["metricas"]] == ["fups", "numeros_captados", "indicacoes"]
