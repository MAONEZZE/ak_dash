"""Configuração: defaults dos workers das planilhas."""
import os
from datetime import time

from app import config


def test_workers_desligados_por_padrao(monkeypatch):
    for nome in (
        "WORKERS_ATIVOS",
        "WORKER_INTERVALO_SEGUNDOS",
        "WORKER_PIPEDRIVE_INTERVALO_SEGUNDOS",
        "GOOGLE_SERVICE_ACCOUNT_JSON",
        "PLANILHA_SDRS_ID",
        "PLANILHA_CLOSERS_ID",
        "PLANILHA_FUNIL_LINKEDIN_ID",
        "PLANILHA_FUNIL_INSTAGRAM_ID",
    ):
        monkeypatch.delenv(nome, raising=False)

    s = config.Settings()

    assert s.workers_ativos is False
    assert s.worker_intervalo_segundos == 5.0
    assert s.worker_pipedrive_intervalo_segundos == 60.0
    assert s.google_service_account_json is None
    assert s.planilha_sdrs_id is None
    assert s.planilha_closers_id is None
    assert s.planilha_funil_linkedin_id is None
    assert s.planilha_funil_instagram_id is None


def test_settings_le_envs_dos_workers(monkeypatch):
    monkeypatch.setenv("WORKERS_ATIVOS", " TRUE ")
    monkeypatch.setenv("WORKER_INTERVALO_SEGUNDOS", "2.5")
    monkeypatch.setenv("WORKER_PIPEDRIVE_INTERVALO_SEGUNDOS", "90")
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", '{"type": "service_account"}')
    monkeypatch.setenv("PLANILHA_FUNIL_LINKEDIN_ID", "abc")
    monkeypatch.setenv("PLANILHA_FUNIL_INSTAGRAM_ID", "")
    monkeypatch.delenv("PLANILHA_SDRS_ID", raising=False)
    monkeypatch.delenv("PLANILHA_CLOSERS_ID", raising=False)

    s = config.Settings()

    assert s.workers_ativos is True
    assert s.worker_intervalo_segundos == 2.5
    assert s.worker_pipedrive_intervalo_segundos == 90.0
    assert s.google_service_account_json == '{"type": "service_account"}'
    assert s.planilha_funil_linkedin_id == "abc"
    assert s.planilha_funil_instagram_id is None
    assert s.planilha_sdrs_id is None


def test_settings_le_envs_do_worker_financeiro(monkeypatch):
    monkeypatch.setenv("PLANILHA_FINANCEIRO_ID", "fin")
    monkeypatch.setenv("PLANILHA_FINANCEIRO_ANO", "2027")

    s = config.Settings()

    assert s.planilha_financeiro_id == "fin"
    assert s.planilha_financeiro_ano == 2027

    monkeypatch.delenv("PLANILHA_FINANCEIRO_ID", raising=False)
    monkeypatch.delenv("PLANILHA_FINANCEIRO_ANO", raising=False)

    s = config.Settings()

    assert s.planilha_financeiro_id is None
    assert s.planilha_financeiro_ano == 2026


def test_settings_le_env_do_worker_de_logs(monkeypatch):
    monkeypatch.setenv("PLANILHA_LOGS_ID", "logs")

    s = config.Settings()

    assert s.planilha_logs_id == "logs"

    monkeypatch.setenv("PLANILHA_LOGS_ID", "")

    s = config.Settings()

    assert s.planilha_logs_id is None


def test_expediente_padrao_10_as_19_e_lido_das_envs(monkeypatch):
    monkeypatch.delenv("EXPEDIENTE_INICIO", raising=False)
    monkeypatch.delenv("EXPEDIENTE_FIM", raising=False)

    s = config.Settings()

    assert s.expediente_inicio == time(10, 0)
    assert s.expediente_fim == time(19, 0)

    monkeypatch.setenv("EXPEDIENTE_INICIO", "09:30")
    monkeypatch.setenv("EXPEDIENTE_FIM", "18:00")

    s = config.Settings()

    assert s.expediente_inicio == time(9, 30)
    assert s.expediente_fim == time(18, 0)


def test_dias_mes_padrao_20_e_lido_da_env(monkeypatch):
    monkeypatch.delenv("DIAS_MES", raising=False)

    assert config.Settings().dias_mes == 20

    monkeypatch.setenv("DIAS_MES", "21")

    assert config.Settings().dias_mes == 21


def test_meta_num_captados_mes_padrao_250_e_lida_da_env(monkeypatch):
    monkeypatch.delenv("META_NUM_CAPTADOS_MES", raising=False)

    assert config.Settings().meta_num_captados_mes == 250

    monkeypatch.setenv("META_NUM_CAPTADOS_MES", "300")

    assert config.Settings().meta_num_captados_mes == 300


def test_ote_100_lida_da_env_e_none_quando_vazia_ou_ausente(monkeypatch):
    monkeypatch.delenv("OTE_100", raising=False)

    assert config.Settings().ote_100 is None

    monkeypatch.setenv("OTE_100", "")

    assert config.Settings().ote_100 is None

    monkeypatch.setenv("OTE_100", "2000")

    assert config.Settings().ote_100 == 2000.0


def test_settings_le_envs_do_pipedrive(monkeypatch):
    monkeypatch.setenv("PIPE_TOKEN", "tok")
    monkeypatch.setenv("PIPE_BASE_URL_V2", "https://x.pipedrive.com/api/v2/")
    monkeypatch.setenv("PIPE_ID_PIPELINE_INSTAGRAM", "3")
    monkeypatch.setenv("PIPE_ID_ABORDADOS_PIPELINE_PRINCIPAL", "11")
    monkeypatch.setenv("PIPE_ID_RESPONDIDOS_PIPELINE_PRINCIPAL", "12")
    monkeypatch.setenv("PIPE_ID_ABORDADOS_PIPELINE_INSTAGRAM", "21")
    monkeypatch.setenv("PIPE_ID_RESPONDIDOS_PIPELINE_INSTAGRAM", "22")
    monkeypatch.setenv("PIPE_ID_ETIQUETA_NEGOCIO_LINKEDIN", "101")
    monkeypatch.setenv("PIPE_ID_ETIQUETA_NEGOCIO_INDICACAO", "102")

    s = config.Settings()

    assert s.pipe_token == "tok"
    assert s.pipe_base_url_v2 == "https://x.pipedrive.com/api/v2"
    assert s.pipe_id_pipeline_instagram == 3
    assert s.pipe_id_abordados_pipeline_principal == 11
    assert s.pipe_id_respondidos_pipeline_principal == 12
    assert s.pipe_id_abordados_pipeline_instagram == 21
    assert s.pipe_id_respondidos_pipeline_instagram == 22
    assert s.pipe_id_etiqueta_negocio_linkedin == 101
    assert s.pipe_id_etiqueta_negocio_indicacao == 102

    monkeypatch.setenv("PIPE_TOKEN", "")
    monkeypatch.delenv("PIPE_ID_PIPELINE_INSTAGRAM", raising=False)

    s = config.Settings()

    assert s.pipe_token is None
    assert s.pipe_id_pipeline_instagram is None


def test_envs_do_pipeline_principal_vem_do_env(monkeypatch):
    monkeypatch.setenv("PIPE_ID_INSCRITO_PIPELINE_PRINCIPAL", "7")
    monkeypatch.setenv("PIPE_ID_ONBOARDING_AGENDADO_PIPELINE_PRINCIPAL", "44")
    monkeypatch.setenv("PIPE_ID_ONBOARDING_REALIZADO_PIPELINE_PRINCIPAL", "46")
    monkeypatch.setenv("PIPE_ID_OPORTUNIDADES_PIPELINE_PRINCIPAL", "1")
    monkeypatch.setenv("PIPE_ID_ETIQUETA_NEGOCIO_INSTAGRAM", "127")
    monkeypatch.setenv("PIPE_ID_INSCRITO_PIPELINE_LINKEDIN", "99")

    s = config.Settings()

    assert s.pipe_id_inscrito_pipeline_principal == 7
    assert s.pipe_id_onboarding_agendado_pipeline_principal == 44
    assert s.pipe_id_onboarding_realizado_pipeline_principal == 46
    assert s.pipe_id_oportunidades_pipeline_principal == 1
    assert s.pipe_id_etiqueta_negocio_instagram == 127
    assert not hasattr(s, "pipe_id_inscrito_pipeline_linkedin")

    monkeypatch.delenv("PIPE_ID_OPORTUNIDADES_PIPELINE_PRINCIPAL")

    assert config.Settings().pipe_id_oportunidades_pipeline_principal is None


def test_schema_vem_de_nome_schema(monkeypatch):
    monkeypatch.setenv("NOME_SCHEMA", "dash_x")
    monkeypatch.setenv("SUPABASE_SCHEMA", "dash2")

    s = config.Settings()

    assert s.supabase_schema == "dash_x"

    monkeypatch.delenv("NOME_SCHEMA", raising=False)

    assert config.Settings().supabase_schema == "dash_new"


def test_etiqueta_pessoa_le_env_pelo_canal_e_nome_da_conta(monkeypatch):
    monkeypatch.setenv("PIPE_ID_ETIQUETA_PESSOA_LINKEDIN_LETICIA_SOUZA", "55")
    monkeypatch.setenv("PIPE_ID_ETIQUETA_PESSOA_INSTAGRAM_JACOB", "66")
    monkeypatch.delenv("PIPE_ID_ETIQUETA_PESSOA_LINKEDIN_MARY", raising=False)

    assert config.etiqueta_pessoa("linkedin", "Letícia Souza") == 55
    assert config.etiqueta_pessoa("instagram", "jacob") == 66
    assert config.etiqueta_pessoa("linkedin", "Mary") is None


def test_donos_sdr_vem_das_envs_com_prefixo(monkeypatch):
    from app.config import donos_sdr

    for nome in [n for n in os.environ if n.startswith("PIPE_ID_USUARIO_SDR_")]:
        monkeypatch.delenv(nome)
    monkeypatch.setenv("PIPE_ID_USUARIO_SDR_JUCA", "28932026")
    monkeypatch.setenv("PIPE_ID_USUARIO_SDR_JENNIFER", "27369234")
    monkeypatch.setenv("PIPE_ID_USUARIO_CLOSER_JACOB", "1")

    assert donos_sdr() == {28932026: "juca", 27369234: "jennifer"}


def test_conexao_postgres_vem_das_envs(monkeypatch):
    monkeypatch.setenv("DB_CONNECTION", "postgresql://u:p@h:5432/d")
    monkeypatch.setenv("DB_SCHEMA", "teste")
    monkeypatch.setenv("JWT_SECRET", "segredo")

    s = config.Settings()

    assert s.db_connection == "postgresql://u:p@h:5432/d"
    assert s.db_schema == "teste"
    assert s.jwt_secret == "segredo"

    monkeypatch.delenv("DB_SCHEMA", raising=False)
    monkeypatch.delenv("DB_CONNECTION", raising=False)
    monkeypatch.delenv("JWT_SECRET", raising=False)

    s = config.Settings()

    assert s.db_schema == "public"
    assert s.db_connection is None
    assert s.jwt_secret is None
