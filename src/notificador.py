import html
import os
from typing import Dict

import requests


def _enviar(texto: str) -> bool:
    """Envia uma mensagem HTML pelo bot do Telegram. Sem credenciais, só imprime."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "")

    if not token or not chat_id:
        print(f"[notificador] Modo simulação:\n{texto}\n")
        return True

    payload = {
        "chat_id": chat_id,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    try:
        resposta = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=10
        )
        if resposta.status_code == 200:
            return True
        print(f"[notificador] ERRO HTTP {resposta.status_code}: {resposta.text[:200]}")
        return False
    except requests.Timeout:
        print("[notificador] ERRO: Timeout")
    except requests.ConnectionError:
        print("[notificador] ERRO: Sem conexão")
    except Exception as e:
        print(f"[notificador] ERRO: {e}")
    return False


def formatar_vaga(vaga: Dict) -> str:
    e = lambda campo, padrao="N/A": html.escape(str(vaga.get(campo) or padrao))  # noqa: E731
    icone_tech = "🚀" if vaga.get("tech_core") else "💻"
    linha = "─" * 30
    return (
        f"{icone_tech} <b>Nova Vaga com Alto Fit!</b>\n{linha}\n"
        f"📌 <b>Título:</b> {e('titulo')}\n"
        f"🏢 <b>Empresa:</b> {e('empresa')}\n"
        f"⭐ <b>Match Score:</b> {vaga.get('match_score', 0)}/100\n"
        f"🔬 <b>Tech Core:</b> {'Sim ✓' if vaga.get('tech_core') else 'Não'}\n{linha}\n"
        f"💬 <b>Análise:</b>\n{e('motivo')}\n{linha}\n"
        f"🔗 <a href=\"{html.escape(str(vaga.get('url') or '#'), quote=True)}\">Ver vaga completa</a>"
    )


def enviar_mensagem_telegram(vaga: Dict) -> bool:
    ok = _enviar(formatar_vaga(vaga))
    if ok:
        print(f"[notificador] ✓ Enviado: {vaga.get('titulo')} | Score: {vaga.get('match_score')}")
    return ok


def formatar_alerta_fontes(status: Dict) -> str:
    """Mensagem curta listando só as fontes que falharam."""
    falhas = [f"• <b>{html.escape(nome)}</b>: {html.escape(info['erro'])}"
              for nome, info in status.items() if not info["ok"]]
    if not falhas:
        return ""
    return "⚠️ <b>Agente de Vagas: fontes com erro</b>\n" + "\n".join(falhas)


def enviar_alerta_fontes(status: Dict) -> bool:
    texto = formatar_alerta_fontes(status)
    return _enviar(texto) if texto else True


def enviar_alerta(texto: str) -> bool:
    return _enviar(f"⚠️ <b>Agente de Vagas</b>\n{html.escape(texto)}")
