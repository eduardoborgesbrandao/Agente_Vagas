import main


def test_sem_perfil_para_e_avisa(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "CAMINHO_PERFIL", str(tmp_path / "nao_existe.txt"))
    alertas = []
    monkeypatch.setattr(main, "enviar_alerta", alertas.append)
    monkeypatch.setattr(main, "buscar_vagas", lambda: (_ for _ in ()).throw(AssertionError("não deveria buscar")))
    assert main.main() == 1
    assert alertas and "PERFIL_TXT" in alertas[0]


def test_todas_as_fontes_quebradas_deixa_execucao_vermelha(tmp_path, monkeypatch):
    perfil = tmp_path / "perfil.txt"
    perfil.write_text("Estudante de SI", encoding="utf-8")
    monkeypatch.setattr(main, "CAMINHO_PERFIL", str(perfil))
    monkeypatch.setattr(main, "criar_tabelas", lambda: None)
    monkeypatch.setattr(main, "buscar_vagas", lambda: ([], {"Gupy": {"ok": False, "vagas": 0, "erro": "HTTP 404"}}))
    monkeypatch.setattr(main, "enviar_alerta_fontes", lambda status: True)
    monkeypatch.setattr(main, "enviar_fila", lambda: {"enviadas": 0, "erros_envio": 0})
    monkeypatch.setattr(main, "resumo_banco", lambda: {})
    assert main.main() == 1


def test_cota_diaria_esgotada_adia_o_resto_sem_gravar(monkeypatch):
    chamadas, inseridas, alertas = [], [], []

    def analisar(**kw):
        chamadas.append(kw["titulo"])
        if len(chamadas) == 2:
            raise main.CotaDiariaEsgotada("Cota diária do Gemini esgotada")
        return {"match_score": 90, "tech_core": True, "motivo": "ok"}

    monkeypatch.setattr(main, "vaga_existe", lambda vid: False)
    monkeypatch.setattr(main, "analisar_vaga", analisar)
    monkeypatch.setattr(main, "inserir_vaga", lambda **kw: inseridas.append(kw["vaga_id"]))
    vagas = [{"id": str(i), "titulo": f"V{i}", "descricao": "", "empresa": "X", "url": ""} for i in range(4)]
    resumo = main.processar_vagas(vagas, "perfil")
    assert chamadas == ["V0", "V1"]
    assert inseridas == ["0"]
    assert resumo["adiadas"] == 3 and resumo["aprovadas"] == 1 and resumo["erros_analise"] == 0
