import json
from datetime import datetime, timezone

import pytest
import requests

from src import scraper

AGORA = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
RECENTE_ISO = "2026-12-17T03:00:00.000Z"
ANTIGA_ISO = "2026-12-01T03:00:00.000Z"
RECENTE_TS = str(int(datetime(2026, 12, 17, 3, 0, tzinfo=timezone.utc).timestamp()))


# ── utilitários ───────────────────────────────────────────────

@pytest.mark.parametrize("valor,esperado", [
    (RECENTE_ISO, True),
    (ANTIGA_ISO, False),
    (RECENTE_TS, True),
    (int(RECENTE_TS), True),
    ("", True),            # sem data: deixa passar, a deduplicação resolve
    ("December 3, 2026", True),  # formato desconhecido: deixa passar
])
def test_publicada_recentemente(valor, esperado):
    assert scraper._publicada_recentemente(valor, agora=AGORA) is esperado


@pytest.mark.parametrize("titulo,esperado", [
    ("Estágio em Dados", True),
    ("Software Engineer Intern", True),
    ("Analista Júnior de BI", True),
    ("Especialista de Gestão de Inventário", False),
    ("Senior Backend Engineer", False),
])
def test_e_vaga_entrada(titulo, esperado):
    assert scraper._e_vaga_entrada(titulo) is esperado


def test_remover_html_compacta_espacos():
    assert scraper._remover_html("<p>Olá\n\n<b>mundo</b></p>") == "Olá mundo"


# ── Gupy ──────────────────────────────────────────────────────

def _html_gupy(jobs):
    dados = {"props": {"pageProps": {"initialJobList": {"data": jobs, "pagination": {}}}}}
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(dados)}</script></html>'


def test_parse_gupy_le_next_data():
    jobs = [
        {"id": 1, "name": "Estágio em Desenvolvimento", "careerPageName": "Empresa X",
         "jobUrl": "https://x.gupy.io/jobs/1", "description": "<p>Python e SQL</p>",
         "publishedDate": RECENTE_ISO, "city": "São Paulo", "state": "SP", "workplaceType": "hybrid"},
        {"id": 2, "name": "Estágio antigo", "publishedDate": ANTIGA_ISO},
        {"id": None, "name": "sem id"},
    ]
    vagas = scraper._parse_gupy_html(_html_gupy(jobs), agora=AGORA)
    assert [v["id"] for v in vagas] == ["GUPY_1"]
    assert vagas[0]["empresa"] == "Empresa X"
    assert vagas[0]["descricao"].startswith("Local: São Paulo, SP (hybrid).")
    assert "Python e SQL" in vagas[0]["descricao"]


def test_parse_gupy_sem_next_data_e_erro():
    with pytest.raises(scraper.FonteErro):
        scraper._parse_gupy_html("<html>página nova</html>")


# ── Greenhouse ────────────────────────────────────────────────

def test_parse_greenhouse_filtra_entrada_e_inclui_local():
    dados = {"jobs": [
        {"id": 10, "title": "Software Engineering Intern", "absolute_url": "https://gh/10",
         "content": "&lt;p&gt;desc&lt;/p&gt;", "location": {"name": "São Paulo, Brazil"}},
        {"id": 11, "title": "Staff Engineer", "location": {"name": "Remote"}},
    ]}
    vagas = scraper._parse_greenhouse("stone", dados)
    assert [v["id"] for v in vagas] == ["GH_STONE_10"]
    assert vagas[0]["descricao"].startswith("Local: São Paulo, Brazil.")
    assert vagas[0]["descricao"] == "Local: São Paulo, Brazil. desc"


def test_buscar_greenhouse_tolera_empresa_fora_do_ar(monkeypatch):
    monkeypatch.setattr(scraper, "GREENHOUSE_EMPRESAS", ["ok", "quebrada"])

    class Resp:
        def __init__(self, dados):
            self._dados = dados

        def json(self):
            return self._dados

    def falso_get(url, **kwargs):
        if "quebrada" in url:
            raise requests.HTTPError("404")
        return Resp({"jobs": [{"id": 1, "title": "Estágio TI"}]})

    monkeypatch.setattr(scraper, "_get", falso_get)
    assert len(scraper.buscar_greenhouse()) == 1


def test_buscar_greenhouse_todas_falhando_e_erro(monkeypatch):
    monkeypatch.setattr(scraper, "GREENHOUSE_EMPRESAS", ["a", "b"])
    monkeypatch.setattr(scraper, "_get", lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError()))
    with pytest.raises(scraper.FonteErro):
        scraper.buscar_greenhouse()


# ── Microsoft / Mercado Livre (Eightfold) ─────────────────────

def test_parse_positions_monta_url_absoluta():
    positions = [
        {"id": "45274788", "name": "Estágio em Engenharia", "locations": ["São Paulo, Brazil"],
         "postedTs": RECENTE_TS, "department": "Tech", "workLocationOption": "hybrid",
         "positionUrl": "/careers/job/45274788"},
        {"id": "2", "name": "Especialista de Inventário", "postedTs": RECENTE_TS},
    ]
    vagas = scraper._parse_positions(positions, "MELI", "Mercado Livre",
                                     "https://careers-meli.mercadolibre.com", agora=AGORA, so_entrada=True)
    assert len(vagas) == 1
    assert vagas[0]["url"] == "https://careers-meli.mercadolibre.com/careers/job/45274788"
    assert "Área: Tech" in vagas[0]["descricao"]


def test_parse_positions_formato_errado_e_erro():
    with pytest.raises(scraper.FonteErro):
        scraper._parse_positions(None, "MSFT", "Microsoft", "https://x")


# ── Amazon ────────────────────────────────────────────────────

def test_parse_amazon():
    dados = {"jobs": [{"id_icims": "123", "title": "Intern", "job_path": "/pt/jobs/123",
                       "posted_date": "December 16, 2026", "description_short": "desc"}]}
    vagas = scraper._parse_amazon(dados, agora=AGORA)
    assert vagas[0]["url"] == "https://www.amazon.jobs/pt/jobs/123"


# ── agregador ─────────────────────────────────────────────────

def test_buscar_vagas_registra_status_de_cada_fonte():
    def ok():
        return [{"id": "A"}]

    def quebrada():
        resposta = requests.Response()
        resposta.status_code = 404
        raise requests.HTTPError(response=resposta)

    vagas, status = scraper.buscar_vagas([("Boa", ok), ("Ruim", quebrada)])
    assert vagas == [{"id": "A"}]
    assert status["Boa"] == {"ok": True, "vagas": 1, "erro": ""}
    assert status["Ruim"]["ok"] is False
    assert status["Ruim"]["erro"] == "HTTP 404"


def test_get_tenta_de_novo_no_429(monkeypatch):
    respostas = []
    for codigo in (429, 200):
        r = requests.Response()
        r.status_code = codigo
        respostas.append(r)
    monkeypatch.setattr(scraper.requests, "get", lambda *a, **k: respostas.pop(0))
    monkeypatch.setattr(scraper.time, "sleep", lambda s: None)
    assert scraper._get("https://x").status_code == 200
