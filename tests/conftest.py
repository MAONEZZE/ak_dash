"""Configuração comum da suíte.

DIAS_MES fixo em 20 antes de qualquer import de `app`: `app/config.py` chama `load_dotenv()`, que não
sobrescreve env já definida, e sem isso o DIAS_MES do `.env` local (ex.: 22) vazava para os testes de metas.
"""
import os

os.environ["DIAS_MES"] = "20"
