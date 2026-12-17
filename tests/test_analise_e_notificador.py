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
