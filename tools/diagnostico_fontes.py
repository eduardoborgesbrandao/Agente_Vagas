"""Diagnóstico temporário (rodada 3): roda o scraper novo de verdade."""
import collections
from src.scraper import buscar_vagas

vagas, status = buscar_vagas()
print("\nSTATUS:", status)
por_fonte = collections.Counter(v["id"].split("_")[0] for v in vagas)
print("POR PREFIXO:", dict(por_fonte))
vistos = set()
for v in vagas:
    p = v["id"].split("_")[0]
    if p in vistos:
        continue
    vistos.add(p)
    print(f"\n[{p}] {v['titulo']} | {v['empresa']} | {v['url']}\n   {v['descricao'][:160]}")
