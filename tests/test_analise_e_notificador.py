import pytest

from src import analise, notificador


def test_limpar_resposta_extrai_json_de_texto():
    texto = 'Claro! ```json\n{"match_score": 80, "tech_core": true, "motivo": "ok"}\n```'
    assert analise._limpar_resposta(texto) == '{"match_score": 80, "tech_core": true, "motivo": "ok"}'


def test_limpar_resposta_sem_json_e_erro():
    with pytest.raises(ValueError):
        analise._limpar_resposta("sem json aqui")


def test_validar_resultado_normaliza_tipos():
    assert analise._validar_resultado({"match_score": "77", "tech_core": 1, "motivo": " bom "}) == {
        "match_score": 77, "tech_core": True, "motivo": "bom"}


def test_mensagem_escapa_html():
    texto = notificador.formatar_vaga({"titulo": "Estágio <Dados> & IA", "empresa": "A&B",
                                       "match_score": 80, "url": "https://x?a=1&b=2"})
    assert "Estágio &lt;Dados&gt; &amp; IA" in texto
    assert 'href="https://x?a=1&amp;b=2"' in texto


def test_alerta_lista_so_fontes_com_erro():
    status = {"Gupy": {"ok": False, "vagas": 0, "erro": "HTTP 404"},
              "Amazon": {"ok": True, "vagas": 3, "erro": ""}}
    texto = notificador.formatar_alerta_fontes(status)
    assert "Gupy" in texto and "HTTP 404" in texto and "Amazon" not in texto
    assert notificador.formatar_alerta_fontes({"Amazon": status["Amazon"]}) == ""


# ── Novas tentativas no Gemini ────────────────────────────────

from google.genai import errors


class _ClienteFalso:
    """Devolve, em ordem, exceções ou textos de resposta."""

    def __init__(self, respostas):
        self.respostas = list(respostas)
        self.chamadas = 0
        self.models = self

    def generate_content(self, **kwargs):
        self.chamadas += 1
        r = self.respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return type("Resp", (), {"text": r})()


def _erro(codigo, extra=""):
    return errors.APIError(codigo, {"error": {"code": codigo, "message": f"falha {extra}"}})


@pytest.fixture
def sem_espera(monkeypatch):
    esperas = []
    monkeypatch.setattr(analise, "_dormir", esperas.append)
    monkeypatch.setattr(analise, "PAUSA_ENTRE_CHAMADAS", 0)
    monkeypatch.setattr(analise, "gemini_api_key", lambda: "chave")
    return esperas


def _usar_cliente(monkeypatch, cliente):
    monkeypatch.setattr(analise.genai, "Client", lambda api_key: cliente)


OK = '{"match_score": 80, "tech_core": true, "motivo": "ok"}'


def test_tenta_de_novo_no_503_e_no_429(monkeypatch, sem_espera):
    cliente = _ClienteFalso([_erro(503), _erro(429), OK])
    _usar_cliente(monkeypatch, cliente)
    assert analise.analisar_vaga("Estágio", "desc", "perfil")["match_score"] == 80
    assert cliente.chamadas == 3
    assert sem_espera == [10, 30]


def test_usa_o_retry_delay_sugerido_pelo_gemini(monkeypatch, sem_espera):
    erro = errors.APIError(429, {"error": {"code": 429, "details": [{"retryDelay": "42s"}]}})
    _usar_cliente(monkeypatch, _ClienteFalso([erro, OK]))
    analise.analisar_vaga("Estágio", "desc", "perfil")
    assert sem_espera == [42]


def test_desiste_depois_das_tentativas(monkeypatch, sem_espera):
    cliente = _ClienteFalso([_erro(503)] * 4)
    _usar_cliente(monkeypatch, cliente)
    with pytest.raises(Exception, match="Erro na API do Gemini"):
        analise.analisar_vaga("Estágio", "desc", "perfil")
    assert cliente.chamadas == 4


def test_erro_que_nao_e_temporario_nao_repete(monkeypatch, sem_espera):
    cliente = _ClienteFalso([_erro(400)])
    _usar_cliente(monkeypatch, cliente)
    with pytest.raises(Exception):
        analise.analisar_vaga("Estágio", "desc", "perfil")
    assert cliente.chamadas == 1 and sem_espera == []


def test_cota_diaria_para_na_hora(monkeypatch, sem_espera):
    cliente = _ClienteFalso([_erro(429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier")])
    _usar_cliente(monkeypatch, cliente)
    with pytest.raises(analise.CotaDiariaEsgotada):
        analise.analisar_vaga("Estágio", "desc", "perfil")
    assert cliente.chamadas == 1


def test_json_invalido_tenta_mais_uma_vez(monkeypatch, sem_espera):
    cliente = _ClienteFalso(["sem json", OK])
    _usar_cliente(monkeypatch, cliente)
    assert analise.analisar_vaga("Estágio", "desc", "perfil")["motivo"] == "ok"
    assert cliente.chamadas == 2
