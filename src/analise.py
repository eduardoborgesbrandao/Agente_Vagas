import json
import os
import re
import time

from google import genai
from google.genai import types
from config.configuracoes import gemini_api_key, MODELO_GEMINI

# O plano gratuito do Gemini limita requisições por minuto. Uma pausa entre as
# chamadas evita estourar esse limite quando muitas vagas chegam de uma vez.
PAUSA_ENTRE_CHAMADAS = float(os.getenv("GEMINI_PAUSA_SEGUNDOS", "6"))
# Esperas antes de cada nova tentativa quando o Gemini responde 429 ou 5xx.
ESPERAS_RETRY = (10, 30, 60)
ESPERA_MAXIMA = 90
CODIGOS_TEMPORARIOS = {429, 500, 502, 503, 504}

_dormir = time.sleep
_ultima_chamada = 0.0


class CotaDiariaEsgotada(Exception):
    """A cota diária acabou: não adianta insistir até ela reiniciar."""


SYSTEM_PROMPT = """
Você é um recrutador técnico sênior e um sistema automatizado de triagem.
Sua única função é comparar uma vaga com o currículo do candidato e retornar uma avaliação.
A vaga se for presencial ou híbrida deve ser em São Paulo - SP, se for 100% remoto apenas cheque se pedem que seja residente de algum país em específico, se não pedirem então pode mandar por que a localização não vai importar.

REGRAS ABSOLUTAS DE ELIMINAÇÃO (SCORE ABAIXO DE 50):
- Se a vaga for estritamente administrativa (RH, Financeiro, Auxiliar de Escritório) e não envolver tecnologia.
- Se a vaga exigir graduação exclusiva em cursos fora de Sistemas de Informação, Ciência da Computação ou outros cursos relacionados a tecnologia.
- Se for vaga de suporte Nível 1 puramente focado em atendimento telefônico.
- Se a vaga for exclusiva para um grupo específico (programa afirmativo) e o currículo não indicar que o candidato faz parte desse grupo.

REGRAS DE FORMATAÇÃO:
- Retorne SOMENTE o objeto JSON, sem nenhum texto antes ou depois
- Não use blocos de código markdown (sem ```json)
- O JSON deve conter exatamente três chaves: match_score, tech_core, motivo
- match_score: inteiro entre 0 e 100
- tech_core: booleano (true se a empresa tem tecnologia como produto principal)
- motivo: string com no máximo 2 linhas justificando a nota

Exemplo do formato esperado:
{"match_score": 30, "tech_core": false, "motivo": "Vaga com foco administrativo em RH, sem alinhamento com Sistemas de Informação ou stack de desenvolvimento."}
""".strip()

def _limpar_resposta(texto: str) -> str:
    texto = texto.strip()
    inicio = texto.find('{')
    fim = texto.rfind('}')

    if inicio == -1 or fim == -1:
        raise ValueError("Formato JSON não encontrado na resposta.")

    return texto[inicio:fim + 1]

def _validar_resultado(dados: dict) -> dict:
    return {
        'match_score': int(dados.get('match_score', 0)),
        'tech_core': bool(dados.get('tech_core', False)),
        'motivo': str(dados.get('motivo', '')).strip()
    }

def _cota_diaria(e: Exception) -> bool:
    return getattr(e, "code", None) == 429 and "PerDay" in str(e)


def _espera_sugerida(e: Exception):
    """O 429 do Gemini costuma dizer quanto esperar (retryDelay: '37s')."""
    achado = re.search(r"retryDelay['\"]?\s*:\s*['\"](\d+(?:\.\d+)?)s", str(e))
    return float(achado.group(1)) if achado else None


def _respeitar_pausa():
    global _ultima_chamada
    falta = PAUSA_ENTRE_CHAMADAS - (time.monotonic() - _ultima_chamada)
    if falta > 0:
        _dormir(falta)
    _ultima_chamada = time.monotonic()


def _gerar_com_retry(client, **kwargs):
    """Chama o Gemini tentando de novo nos erros temporários (429 por minuto e 5xx)."""
    for tentativa, espera in enumerate((*ESPERAS_RETRY, None), start=1):
        _respeitar_pausa()
        try:
            return client.models.generate_content(**kwargs)
        except Exception as e:
            if _cota_diaria(e):
                raise CotaDiariaEsgotada(f"Cota diária do Gemini esgotada: {str(e)[:150]}")
            if getattr(e, "code", None) not in CODIGOS_TEMPORARIOS or espera is None:
                raise
            espera = min(max(espera, _espera_sugerida(e) or 0), ESPERA_MAXIMA)
            print(f"[analise] Gemini respondeu {e.code}; nova tentativa em {espera:.0f}s ({tentativa}/{len(ESPERAS_RETRY)})")
            _dormir(espera)


def analisar_vaga(titulo: str, descricao_vaga: str, curriculo_usuario: str) -> dict:
    client = genai.Client(api_key=gemini_api_key())

    prompt_usuario = (
        f"VAGA: {titulo}\n\n"
        f"DESCRIÇÃO:\n{descricao_vaga}\n\n"
        f"CURRÍCULO DO CANDIDATO:\n{curriculo_usuario}"
    )

    # Duas tentativas só para resposta fora do formato JSON.
    # Erros da API já tiveram as novas tentativas dentro de _gerar_com_retry.
    for tentativa in range(1, 3):
        try:
            resposta = _gerar_com_retry(
                client,
                model=MODELO_GEMINI,
                contents=prompt_usuario,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.1,
                    response_mime_type="application/json",
                )
            )
        except CotaDiariaEsgotada:
            raise
        except Exception as e:
            raise Exception(f"Erro na API do Gemini: {e}")

        try:
            texto_limpo = _limpar_resposta(resposta.text or "")
            return _validar_resultado(json.loads(texto_limpo))
        except (json.JSONDecodeError, ValueError) as e:
            if tentativa == 2:
                raise ValueError(f"Falha ao decodificar JSON: {e}")
