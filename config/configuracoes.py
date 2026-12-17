import os
from dotenv import load_dotenv

load_dotenv()

MATCH_SCORE_MINIMO = 75
LIMITE_ENVIOS_DIA = 7
MODELO_GEMINI = os.getenv("GEMINI_MODEL") or "gemini-2.5-flash"
CAMINHO_PERFIL = os.getenv("PERFIL_PATH", "perfil.txt")


def gemini_api_key() -> str:
    """Lida só na hora do uso, para os testes rodarem sem chave."""
    chave = os.getenv("GEMINI_API_KEY", "")
    if not chave:
        raise ValueError("GEMINI_API_KEY não encontrada. Configure no .env ou nos Secrets do GitHub.")
    return chave
