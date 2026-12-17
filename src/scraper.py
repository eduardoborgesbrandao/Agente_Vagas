"""Coleta de vagas em várias fontes.

Cada fonte tem duas partes:
- uma função `_parse_*` pura, que recebe a resposta já baixada e devolve a lista
  de vagas no formato padrão (testável sem internet);
- uma função `buscar_*`, que faz a requisição e chama o parser.

Erros de rede ou de formato NÃO são engolidos aqui: sobem como exceção para
`buscar_vagas`, que registra o status de cada fonte. Assim uma fonte quebrada
aparece no resumo e no alerta do Telegram, em vez de virar "0 vagas" em silêncio.
"""
import html
import json
import re
import time
from datetime import datetime, timezone, timedelta
from urllib.parse import quote

import requests

JANELA_HORAS = 30
TIMEOUT = 20

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# Termos buscados no portal da Gupy (cada termo traz as 12 vagas mais recentes)
GUPY_TERMOS = [
    "estágio tecnologia",
    "estágio desenvolvimento",
    "estágio dados",
    "estágio software",
    "estágio inteligência artificial",
]

# Empresas com página ativa no Greenhouse (conferido em dez/2026).
# Para adicionar uma empresa, use o slug de boards.greenhouse.io/<slug>.
GREENHOUSE_EMPRESAS = [
    "nubank", "stone", "ebanx", "quintoandar", "vtex", "wildlifestudios",
    "c6bank", "inter", "xpinc", "gympass", "rdstation",
]

# Palavras-chave que identificam vaga de entrada (estágio/júnior)
KEYWORDS_ENTRADA = [
    "intern", "internship", "estágio", "estagio", "estagiário", "estagiario",
    "junior", "júnior", "trainee", "entry",
]


class FonteErro(Exception):
    """A fonte respondeu algo inesperado (formato mudou, endpoint saiu do ar...)."""


# ─────────────────────────────────────────
# UTILITÁRIOS
# ─────────────────────────────────────────

def _para_datetime(valor):
    """Aceita ISO 8601 ('2026-12-01T10:00:00Z') ou timestamp em segundos."""
    if valor in (None, ""):
        return None
    if isinstance(valor, (int, float)) or str(valor).isdigit():
        return datetime.fromtimestamp(int(valor), tz=timezone.utc)
    texto = str(valor).replace("Z", "+00:00")
    data = datetime.fromisoformat(texto)
    if data.tzinfo is None:
        data = data.replace(tzinfo=timezone.utc)
    return data


def _publicada_recentemente(valor, agora=None) -> bool:
    """Sem data conhecida, a vaga passa (a deduplicação evita repetição)."""
    try:
        data = _para_datetime(valor)
    except (ValueError, OverflowError, OSError):
        return True
    if data is None:
        return True
    agora = agora or datetime.now(timezone.utc)
    return data >= agora - timedelta(hours=JANELA_HORAS)


def _remover_html(texto) -> str:
    # O Greenhouse manda o HTML escapado (&lt;p&gt;), por isso o unescape vem antes
    sem_tags = re.sub(r"<[^>]+>", " ", html.unescape(str(texto or "")))
    return re.sub(r"\s+", " ", sem_tags).strip()


def _e_vaga_entrada(titulo: str) -> bool:
    titulo_lower = (titulo or "").lower()
    return any(k in titulo_lower for k in KEYWORDS_ENTRADA)


def _vaga(id_, titulo, empresa, url, descricao, local=""):
    descricao = _remover_html(descricao)
    if local:
        descricao = f"Local: {local}. {descricao}"
    return {
        "id": id_,
        "titulo": titulo.strip(),
        "empresa": empresa,
        "url": url,
        "descricao": descricao[:2000],
    }


def _get(url, tentativas=3, espera=5, **kwargs):
    """GET com nova tentativa para limite de requisições (429) e erros 5xx."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    headers.update(kwargs.pop("headers", {}))
    for tentativa in range(1, tentativas + 1):
        resposta = requests.get(url, headers=headers, timeout=TIMEOUT, **kwargs)
        temporario = resposta.status_code == 429 or resposta.status_code >= 500
        if temporario and tentativa < tentativas:
            time.sleep(espera * tentativa)
            continue
        resposta.raise_for_status()
        return resposta


# ─────────────────────────────────────────
# GUPY
# A API antiga (employability-portal.gupy.io) passou a responder 404.
# O portal (portal.gupy.io) entrega as vagas da busca embutidas no HTML,
# no bloco __NEXT_DATA__ do Next.js; lemos esse JSON.
# ─────────────────────────────────────────

def _parse_gupy_html(html: str, agora=None) -> list:
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise FonteErro("bloco __NEXT_DATA__ não encontrado na página da Gupy")
    dados = json.loads(m.group(1))
    lista = (
        dados.get("props", {}).get("pageProps", {})
        .get("initialJobList", {}).get("data")
    )
    if not isinstance(lista, list):
        raise FonteErro("formato da busca da Gupy mudou (initialJobList.data ausente)")

    vagas = []
    for job in lista:
        vaga_id, titulo = job.get("id"), job.get("name", "")
        if not vaga_id or not titulo:
            continue
        if not _publicada_recentemente(job.get("publishedDate"), agora):
            continue
        local = ", ".join(x for x in (job.get("city"), job.get("state")) if x)
        if job.get("workplaceType"):
            local = f"{local} ({job['workplaceType']})" if local else job["workplaceType"]
        vagas.append(_vaga(
            f"GUPY_{vaga_id}", titulo, job.get("careerPageName") or "Empresa (Gupy)",
            job.get("jobUrl", ""), job.get("description") or f"Vaga para {titulo}.", local,
        ))
    return vagas


def buscar_gupy() -> list:
    vagas, vistos = [], set()
    for termo in GUPY_TERMOS:
        url = f"https://portal.gupy.io/job-search/term={quote(termo)}"
        html = _get(url, headers={"Accept": "text/html"}).text
        for vaga in _parse_gupy_html(html):
            if vaga["id"] not in vistos:
                vistos.add(vaga["id"])
                vagas.append(vaga)
    return vagas


# ─────────────────────────────────────────
# GREENHOUSE (API pública — várias empresas)
# ─────────────────────────────────────────

def _parse_greenhouse(slug: str, dados: dict) -> list:
    jobs = dados.get("jobs")
    if not isinstance(jobs, list):
        raise FonteErro(f"greenhouse/{slug}: resposta sem lista 'jobs'")
    vagas = []
    for job in jobs:
        titulo, vaga_id = job.get("title", ""), job.get("id")
        if not vaga_id or not titulo or not _e_vaga_entrada(titulo):
            continue
        local = (job.get("location") or {}).get("name", "")
        vagas.append(_vaga(
            f"GH_{slug.upper()}_{vaga_id}", titulo, slug.title(),
            job.get("absolute_url", ""), job.get("content") or f"Vaga {titulo}.", local,
        ))
    return vagas


def buscar_greenhouse() -> list:
    vagas, falhas = [], []
    for slug in GREENHOUSE_EMPRESAS:
        try:
            dados = _get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true").json()
            vagas += _parse_greenhouse(slug, dados)
        except Exception as e:  # uma empresa fora do ar não derruba as outras
            falhas.append(f"{slug} ({e.__class__.__name__})")
    if falhas and len(falhas) == len(GREENHOUSE_EMPRESAS):
        raise FonteErro("todas as empresas falharam: " + ", ".join(falhas))
    if falhas:
        print(f"[scraper:greenhouse] empresas com erro: {', '.join(falhas)}")
    return vagas


# ─────────────────────────────────────────
# AMAZON
# ─────────────────────────────────────────

AMAZON_URL = (
    "https://www.amazon.jobs/pt/search.json"
    "?radius=24km"
    "&facets%5B%5D=normalized_country_code&facets%5B%5D=normalized_state_name"
    "&facets%5B%5D=normalized_city_name&facets%5B%5D=location"
    "&facets%5B%5D=business_category&facets%5B%5D=category"
    "&facets%5B%5D=schedule_type_id&facets%5B%5D=employee_class"
    "&facets%5B%5D=normalized_location&facets%5B%5D=job_function_id"
    "&facets%5B%5D=is_manager&facets%5B%5D=is_intern"
    "&offset=0&result_limit=50&sort=recent"
    "&latitude=-23.56283&longitude=-46.65474&base_query=Intern"
    "&city=S%C3%A3o+Paulo&country=BRA&region=S%C3%A3o+Paulo"
)


def _parse_amazon(dados: dict, agora=None) -> list:
    jobs = dados.get("jobs")
    if not isinstance(jobs, list):
        raise FonteErro("amazon: resposta sem lista 'jobs'")
    vagas = []
    for job in jobs:
        vaga_id = job.get("id_icims") or job.get("id")
        titulo = job.get("title", "")
        if not vaga_id or not titulo:
            continue
        if not _publicada_recentemente(job.get("posted_date"), agora):
            continue
        caminho = job.get("job_path", "")
        vagas.append(_vaga(
            f"AMAZON_{vaga_id}", titulo, "Amazon",
            f"https://www.amazon.jobs{caminho}" if caminho else "",
            job.get("description") or job.get("description_short") or f"Vaga {titulo} na Amazon.",
            job.get("normalized_location", ""),
        ))
    return vagas


def buscar_amazon() -> list:
    return _parse_amazon(_get(AMAZON_URL, headers={"Referer": "https://www.amazon.jobs/"}).json())


# ─────────────────────────────────────────
# MICROSOFT e MERCADO LIVRE
# Os dois sites de carreira usam a mesma plataforma (Eightfold) e devolvem
# uma lista 'positions'. A lista traz só o resumo da vaga (sem descrição).
# ─────────────────────────────────────────

MICROSOFT_URL = (
    "https://apply.careers.microsoft.com/api/pcsx/search?domain=microsoft.com&query="
    "&location=S%C3%A3o+Paulo%2C+State+of+S%C3%A3o+Paulo%2C+Brazil&start=0&sort_by=distance"
    "&filter_include_remote=1&filter_seniority=Intern&filter_seniority=Entry"
)
MERCADOLIVRE_URL = (
    "https://careers-meli.mercadolibre.com/api/positions"
    "?start=0&num=50&query=Est%C3%A1gio&location=SP%2C+Brazil&sort_by=timestamp"
)


def _parse_positions(positions, prefixo, empresa, base_url, agora=None, so_entrada=False) -> list:
    if not isinstance(positions, list):
        raise FonteErro(f"{empresa}: resposta sem lista 'positions'")
    vagas = []
    for job in positions:
        vaga_id, titulo = job.get("id"), job.get("name", "")
        if not vaga_id or not titulo:
            continue
        if so_entrada and not _e_vaga_entrada(titulo):
            continue
        if not _publicada_recentemente(job.get("postedTs"), agora):
            continue
        locais = job.get("locations") or []
        local = "; ".join(locais) if isinstance(locais, list) else str(locais)
        if job.get("workLocationOption"):
            local = f"{local} ({job['workLocationOption']})"
        caminho = job.get("positionUrl") or ""
        url = caminho if caminho.startswith("http") else f"{base_url}{caminho}"
        resumo = f"Vaga {titulo} na {empresa}. Área: {job.get('department') or 'não informada'}."
        vagas.append(_vaga(f"{prefixo}_{vaga_id}", titulo, empresa, url, resumo, local))
    return vagas


def buscar_microsoft() -> list:
    dados = _get(MICROSOFT_URL).json()
    positions = (dados.get("data") or {}).get("positions")
    return _parse_positions(positions, "MSFT", "Microsoft", "https://apply.careers.microsoft.com")


def buscar_mercadolivre() -> list:
    dados = _get(MERCADOLIVRE_URL).json()
    return _parse_positions(
        dados.get("positions"), "MELI", "Mercado Livre",
        "https://careers-meli.mercadolibre.com", so_entrada=True,
    )


# ─────────────────────────────────────────
# ENTRADA PRINCIPAL
# ─────────────────────────────────────────

FONTES = [
    ("Gupy", buscar_gupy),
    ("Greenhouse", buscar_greenhouse),
    ("Amazon", buscar_amazon),
    ("Microsoft", buscar_microsoft),
    ("Mercado Livre", buscar_mercadolivre),
]


def _descrever_erro(e: Exception) -> str:
    if isinstance(e, requests.HTTPError) and e.response is not None:
        return f"HTTP {e.response.status_code}"
    if isinstance(e, requests.Timeout):
        return "timeout"
    if isinstance(e, requests.ConnectionError):
        return "sem conexão"
    return f"{e.__class__.__name__}: {e}"[:150]


def buscar_vagas(fontes=None):
    """Devolve (vagas, status), onde status = {fonte: {"ok": bool, "vagas": n, "erro": str}}."""
    todas, status = [], {}
    for nome, func in fontes or FONTES:
        try:
            resultado = func()
            status[nome] = {"ok": True, "vagas": len(resultado), "erro": ""}
            print(f"[scraper] {nome}: {len(resultado)} vagas")
            todas += resultado
        except Exception as e:
            status[nome] = {"ok": False, "vagas": 0, "erro": _descrever_erro(e)}
            print(f"[scraper] {nome}: ERRO - {status[nome]['erro']}")
    print(f"[scraper] Total: {len(todas)} vagas de {len(status)} fontes")
    return todas, status
