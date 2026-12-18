import sys

from config.configuracoes import MATCH_SCORE_MINIMO, LIMITE_ENVIOS_DIA, CAMINHO_PERFIL
from src.database import (
    criar_tabelas, vaga_existe, inserir_vaga, buscar_fila,
    marcar_enviada, contar_enviadas_hoje, resumo_banco
)
from src.scraper import buscar_vagas
from src.analise import analisar_vaga, CotaDiariaEsgotada
from src.notificador import enviar_mensagem_telegram, enviar_alerta_fontes, enviar_alerta

def processar_vagas(vagas: list, curriculo: str) -> dict:
    novas = duplicatas = aprovadas = reprovadas = erros_analise = adiadas = 0
    cota_esgotada = False

    for vaga in vagas:
        vaga_id = vaga["id"]

        if vaga_existe(vaga_id):
            duplicatas += 1
            continue

        novas += 1

        # Vagas não analisadas não vão para o banco, então voltam na próxima execução.
        if cota_esgotada:
            adiadas += 1
            continue

        try:
            analise = analisar_vaga(
                titulo=vaga["titulo"],
                descricao_vaga=vaga["descricao"],
                curriculo_usuario=curriculo
            )

            match_score = analise["match_score"]
            tech_core = analise["tech_core"]
            motivo = analise["motivo"]

            if match_score >= MATCH_SCORE_MINIMO:
                status = "queue"
                aprovadas += 1
            else:
                status = "rejected"
                reprovadas += 1

            inserir_vaga(
                vaga_id=vaga_id, empresa=vaga["empresa"], titulo=vaga["titulo"],
                url=vaga["url"], match_score=match_score, tech_core=tech_core,
                motivo=motivo, status=status
            )

        except CotaDiariaEsgotada as e:
            cota_esgotada = True
            adiadas += 1
            print(f"[main] {e}. As vagas restantes ficam para a próxima execução.")
        except Exception as e:
            erros_analise += 1
            print(f"[main] Erro de análise ({vaga['titulo']}): {e}")

    return {
        "novas": novas, "duplicatas": duplicatas, "aprovadas": aprovadas,
        "reprovadas": reprovadas, "erros_analise": erros_analise, "adiadas": adiadas
    }

def enviar_fila() -> dict:
    enviadas_hoje = contar_enviadas_hoje()
    slots_disponiveis = LIMITE_ENVIOS_DIA - enviadas_hoje

    if slots_disponiveis <= 0:
        return {"enviadas": 0, "erros_envio": 0}

    fila = buscar_fila(limite=slots_disponiveis)

    if not fila:
        return {"enviadas": 0, "erros_envio": 0}

    enviadas = erros_envio = 0

    for vaga in fila:
        sucesso = enviar_mensagem_telegram(vaga)
        if sucesso:
            marcar_enviada(vaga["id"])
            enviadas += 1
        else:
            erros_envio += 1

    return {"enviadas": enviadas, "erros_envio": erros_envio}

def _ler_curriculo() -> str:
    """Sem perfil, a IA avaliaria as vagas às cegas; melhor parar e avisar."""
    try:
        with open(CAMINHO_PERFIL, "r", encoding="utf-8") as f:
            texto = f.read().strip()
    except FileNotFoundError:
        texto = ""
    if not texto:
        raise RuntimeError(
            f"Perfil vazio ou ausente ({CAMINHO_PERFIL}). "
            "Configure o secret PERFIL_TXT no GitHub ou crie o arquivo a partir de perfil.example.txt."
        )
    return texto

def main():
    print("Iniciando Job Hunter Agent...")
    try:
        curriculo = _ler_curriculo()
    except RuntimeError as e:
        print(f"[main] {e}")
        enviar_alerta(str(e))
        return 1

    criar_tabelas()

    vagas, status_fontes = buscar_vagas()
    enviar_alerta_fontes(status_fontes)
    resumo_processamento = processar_vagas(vagas, curriculo)
    resumo_envio = enviar_fila()
    estado = resumo_banco()

    print("\n--- RESUMO DA EXECUÇÃO ---")
    print(f"Vagas Encontradas: {len(vagas)}")
    print(f"Novas: {resumo_processamento['novas']} | Duplicatas: {resumo_processamento['duplicatas']}")
    print(f"Aprovadas: {resumo_processamento['aprovadas']} | Reprovadas: {resumo_processamento['reprovadas']} | Erros de análise: {resumo_processamento['erros_analise']} | Adiadas (cota): {resumo_processamento['adiadas']}")
    print("Fontes: " + " | ".join(
        f"{nome} {'OK' if info['ok'] else 'ERRO'} ({info['vagas'] if info['ok'] else info['erro']})"
        for nome, info in status_fontes.items()))
    print(f"Mensagens Enviadas: {resumo_envio['enviadas']}")
    print(f"Estado DB -> Fila: {estado.get('queue', 0)} | Enviadas: {estado.get('sent', 0)} | Reprovadas: {estado.get('rejected', 0)}")
    print("--------------------------\n")

    # Execução vermelha no Actions quando nada funcionou, para o problema não passar batido
    if status_fontes and not any(info["ok"] for info in status_fontes.values()):
        return 1
    if resumo_processamento["adiadas"]:
        enviar_alerta(
            f"A cota diária do Gemini acabou; {resumo_processamento['adiadas']} vaga(s) "
            "ficam para a próxima execução."
        )
    if resumo_processamento["novas"] and resumo_processamento["erros_analise"] == resumo_processamento["novas"]:
        enviar_alerta("Todas as análises do Gemini falharam nesta execução. Verifique a chave e o modelo.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())