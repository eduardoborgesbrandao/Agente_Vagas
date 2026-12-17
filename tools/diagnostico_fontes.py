"""Diagnóstico temporário (rodada 2): Gupy e candidatos do Greenhouse."""
import json
import re
import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
      "Accept": "application/json, text/plain, */*", "Origin": "https://portal.gupy.io",
      "Referer": "https://portal.gupy.io/"}

GUPY = [
    "https://portal.api.gupy.io/api/job?name=estagio&offset=0&limit=10",
    "https://portal.api.gupy.io/api/v1/job?jobName=estagio&offset=0&limit=10",
    "https://portal.api.gupy.io/api/v2/jobs?jobName=estagio&offset=0&limit=10",
    "https://portal.api.gupy.io/api/v1/jobs?jobName=estagio",
    "https://portal.gupy.io/api/v1/jobs?jobName=estagio&offset=0&limit=10",
    "https://employability-portal.gupy.io/api/v1/jobs?jobName=estagio&offset=0&limit=10",
    "https://employability-portal.gupy.io/api/v2/jobs?jobName=estagio&offset=0&limit=10",
]


def resumo(obj, prof=0):
    if prof > 3:
        return "..."
    if isinstance(obj, dict):
        return {k: resumo(v, prof + 1) for k, v in list(obj.items())[:30]}
    if isinstance(obj, list):
        return [f"lista[{len(obj)}]", resumo(obj[0], prof + 1) if obj else None]
    return str(obj)[:100]


for url in GUPY:
    print("\n=====", url)
    try:
        r = requests.get(url, headers=UA, timeout=20)
        print("status:", r.status_code, r.headers.get("content-type"))
        try:
            print(json.dumps(resumo(r.json()), ensure_ascii=False, indent=1)[:2500])
        except ValueError:
            print(r.text[:200].replace("\n", " "))
    except Exception as e:
        print("erro:", e)

print("\n===== pagina de busca do portal")
try:
    r = requests.get("https://portal.gupy.io/job-search/term=estagio",
                     headers={"User-Agent": UA["User-Agent"]}, timeout=20)
    print("status:", r.status_code, "tamanho:", len(r.text))
    print("hosts de api citados:", sorted(set(re.findall(r'https://[a-z0-9.\-]*api[a-z0-9.\-]*\.gupy\.io[^"\'\s]{0,60}', r.text)))[:20])
    print("tem __NEXT_DATA__:", "__NEXT_DATA__" in r.text)
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', r.text, re.S)
    if m:
        dados = json.loads(m.group(1))
        print(json.dumps(resumo(dados.get("props", {}).get("pageProps", {})), ensure_ascii=False, indent=1)[:3000])
    js = sorted(set(re.findall(r'/_next/static/[^"\']+\.js', r.text)))
    print("bundles js:", len(js))
    achados = set()
    for caminho in js[:40]:
        try:
            t = requests.get("https://portal.gupy.io" + caminho, timeout=20).text
            for h in re.findall(r'https://[a-z0-9.\-]+\.gupy\.io/api[^"\'`\s]{0,80}', t):
                achados.add(h)
            for h in re.findall(r'["\'`](/api/v\d/[a-zA-Z/\-]{3,60})', t):
                achados.add(h)
        except Exception:
            pass
    print("endpoints nos bundles:", sorted(achados)[:40])
except Exception as e:
    print("erro:", e)

print("\n===== greenhouse candidatos")
SLUGS = ["nubank", "stone", "ebanx", "pagarme", "quintoandar", "vtex", "wildlifestudios", "cloudwalk",
         "c6bank", "olist", "contaazul", "wellhub", "gympass", "zup", "dock", "cora", "mercadobitcoin",
         "inter", "xpinc", "creditas", "hashdex", "pismo", "nuvemshop", "tiendanube", "rdstation",
         "pipefy", "conductor", "will", "neon", "unico", "idwall", "kovi", "frete", "loft", "cobli"]
for slug in SLUGS:
    try:
        r = requests.get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", timeout=20)
        if r.status_code != 200:
            print(f"{slug}: {r.status_code}")
            continue
        jobs = r.json().get("jobs", [])
        br = [j for j in jobs if re.search(r"brasil|brazil|são paulo|sao paulo|remote|remoto",
                                           str(j.get("location", {}).get("name", "")), re.I)]
        entrada = [j["title"] for j in br if re.search(r"intern|estágio|estagio|junior|júnior|trainee", j["title"], re.I)]
        print(f"{slug}: 200 | total {len(jobs)} | Brasil/remoto {len(br)} | entrada {len(entrada)} {entrada[:3]}")
    except Exception as e:
        print(f"{slug}: erro {e}")
