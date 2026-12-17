"""Diagnóstico temporário: mostra o formato real das respostas de cada fonte."""
import json
import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept": "application/json"}

ALVOS = {
    "gupy_antigo": "https://employability-portal.gupy.io/api/v1/jobs?jobName=est%C3%A1gio%20tecnologia",
    "gupy_portal_api": "https://portal.api.gupy.io/api/v1/jobs?jobName=est%C3%A1gio&limit=10&offset=0",
    "gupy_portal_api_ti": "https://portal.api.gupy.io/api/v1/jobs?jobName=est%C3%A1gio%20tecnologia&limit=10&offset=0",
    "microsoft_pcsx": "https://apply.careers.microsoft.com/api/pcsx/search?domain=microsoft.com&query=&location=S%C3%A3o+Paulo%2C+State+of+S%C3%A3o+Paulo%2C+Brazil&start=0&sort_by=distance&filter_include_remote=1&filter_seniority=Intern&filter_seniority=Entry",
    "microsoft_pcsx_simples": "https://apply.careers.microsoft.com/api/pcsx/search?domain=microsoft.com&query=intern&location=Brazil&start=0",
    "microsoft_v2": "https://apply.careers.microsoft.com/api/apply/v2/jobs?domain=microsoft.com&query=intern&location=Brazil&start=0&num=10",
    "meli_positions": "https://careers-meli.mercadolibre.com/api/positions?start=0&num=50&query=Est%C3%A1gio&location=SP%2C+Brazil&sort_by=timestamp",
    "meli_v2": "https://careers-meli.mercadolibre.com/api/apply/v2/jobs?domain=mercadolibre.com&query=Est%C3%A1gio&location=Brazil&start=0&num=10",
    "meli_pcsx": "https://careers-meli.mercadolibre.com/api/pcsx/search?domain=mercadolibre.com&query=Est%C3%A1gio&location=Brazil&start=0",
}
GREENHOUSE = ["nubank", "stone", "picpay", "creditas", "loft", "loggi", "ebanx", "hotmart",
              "neon", "pagarme", "doordash", "salesforce", "ifood"]


def resumo(obj, prof=0):
    if prof > 3:
        return "..."
    if isinstance(obj, dict):
        return {k: resumo(v, prof + 1) for k, v in list(obj.items())[:25]}
    if isinstance(obj, list):
        return [f"lista[{len(obj)}]", resumo(obj[0], prof + 1) if obj else None]
    s = str(obj)
    return s[:80]


for nome, url in ALVOS.items():
    print(f"\n===== {nome}")
    try:
        r = requests.get(url, headers=UA, timeout=20)
        print("status:", r.status_code, "| content-type:", r.headers.get("content-type"))
        try:
            print(json.dumps(resumo(r.json()), ensure_ascii=False, indent=1)[:3500])
        except ValueError:
            print("não é JSON:", r.text[:300].replace("\n", " "))
    except Exception as e:
        print("erro:", e)

print("\n===== greenhouse")
for slug in GREENHOUSE:
    try:
        r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", timeout=20)
        n = len(r.json().get("jobs", [])) if r.status_code == 200 else "-"
        print(f"{slug}: status {r.status_code} | vagas abertas: {n}")
    except Exception as e:
        print(f"{slug}: erro {e}")
