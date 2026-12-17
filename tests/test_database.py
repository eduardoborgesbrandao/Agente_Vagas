import pytest

from src import database


@pytest.fixture(autouse=True)
def banco_temporario(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "jobs.db"))
    database.criar_tabelas()


def _inserir(vaga_id, score=80, tech=True, status="queue"):
    database.inserir_vaga(vaga_id, "Empresa", "Título", "https://x", score, tech, "motivo", status)


def test_deduplicacao():
    assert not database.vaga_existe("A")
    _inserir("A")
    assert database.vaga_existe("A")


def test_fila_prioriza_tech_core_e_depois_score():
    _inserir("baixa_tech", score=76, tech=True)
    _inserir("alta_nao_tech", score=95, tech=False)
    _inserir("alta_tech", score=90, tech=True)
    _inserir("reprovada", score=20, status="rejected")
    assert [v["id"] for v in database.buscar_fila(limite=10)] == ["alta_tech", "baixa_tech", "alta_nao_tech"]


def test_marcar_enviada_conta_no_limite_do_dia():
    _inserir("A")
    database.marcar_enviada("A")
    assert database.contar_enviadas_hoje() == 1
    assert database.resumo_banco() == {"sent": 1}
