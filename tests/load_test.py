"""
Script de Testes de Carga e Escalabilidade (Seção 7.7 do Enunciado).
Executa os 4 cenários exigidos: 5, 20, 50 e 100 usuários simultâneos,
coletando latência (média, p50, p95, p99), throughput (ordens/s),
taxa de sucesso, trades executados e uso de CPU/memória via /metrics.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
import random
import statistics
import time
from uuid import uuid4

import httpx

API_BASE_URL = os.getenv("TEST_API_URL", "http://localhost:8000").rstrip("/")
CENARIOS = [5, 20, 50, 100]
ORDENS_POR_USUARIO = int(os.getenv("LOAD_ORDERS_PER_USER", "4"))


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = int(round((pct / 100.0) * (len(sorted_vals) - 1)))
    return round(sorted_vals[max(0, min(idx, len(sorted_vals) - 1))], 2)


def _registrar_usuario(client: httpx.Client, idx: int, cenario: int) -> str:
    email = f"load_{cenario}_{idx}_{uuid4().hex[:8]}@carga.local"
    resp = client.post(
        "/auth/register",
        json={"nome": f"Carga {cenario}-{idx}", "email": email, "senha": "carga123"},
    )
    resp.raise_for_status()
    return resp.json()["token_sessao"]


def executar_cenario(num_usuarios: int) -> dict:
    with httpx.Client(base_url=API_BASE_URL, timeout=30.0) as setup_client:
        metricas_antes = setup_client.get("/metrics").json()
        tokens = [_registrar_usuario(setup_client, i, num_usuarios) for i in range(num_usuarios)]

    ativos = ["ORAT", "BAC", "LISB"]
    latencias_ms: list[float] = []
    sucessos = 0
    erros = 0
    trades_locais = 0
    ordens_abertas_para_limpar: list[tuple[str, int]] = []

    def worker(token: str):
        local_lats: list[float] = []
        local_ok = 0
        local_err = 0
        local_trades = 0
        abertas: list[tuple[str, int]] = []
        headers = {"Authorization": f"Bearer {token}"}

        with httpx.Client(base_url=API_BASE_URL, timeout=30.0) as c:
            for j in range(ORDENS_POR_USUARIO):
                ativo = ativos[(j + random.randint(0, 2)) % len(ativos)]
                preco = round(random.uniform(19.0, 29.0), 2)
                t0 = time.perf_counter()
                try:
                    resp = c.post(
                        "/ordens",
                        headers=headers,
                        json={
                            "ativo_codigo": ativo,
                            "tipo_operacao": "COMPRA",
                            "quantidade": random.randint(1, 3),
                            "preco_limite": preco,
                            "client_order_id": f"ld-{uuid4().hex[:14]}",
                        },
                    )
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    local_lats.append(dt_ms)
                    if resp.status_code == 201:
                        local_ok += 1
                        body = resp.json()
                        local_trades += len(body.get("negociacoes", []))
                        if body["status"] in ("ABERTA", "PARCIALMENTE_EXECUTADA"):
                            abertas.append((token, body["ordem_id"]))
                    else:
                        local_err += 1
                except Exception:
                    local_lats.append((time.perf_counter() - t0) * 1000.0)
                    local_err += 1
        return local_lats, local_ok, local_err, local_trades, abertas

    inicio = time.perf_counter()
    with ThreadPoolExecutor(max_workers=num_usuarios) as pool:
        resultados = list(pool.map(worker, tokens))
    duracao_s = time.perf_counter() - inicio

    for lats, ok, err, tr, abertas in resultados:
        latencias_ms.extend(lats)
        sucessos += ok
        erros += err
        trades_locais += tr
        ordens_abertas_para_limpar.extend(abertas)

    with httpx.Client(base_url=API_BASE_URL, timeout=30.0) as end_client:
        metricas_depois = end_client.get("/metrics").json()
        # Limpeza das ordens abertas geradas no teste para não sobrecarregar o cenário seguinte
        for tok, oid in ordens_abertas_para_limpar[:300]:
            try:
                end_client.delete(f"/ordens/{oid}", headers={"Authorization": f"Bearer {tok}"})
            except Exception:
                pass

    lats_sorted = sorted(latencias_ms)
    total_reqs = sucessos + erros
    throughput = round(total_reqs / max(0.001, duracao_s), 2)

    return {
        "usuarios_simultaneos": num_usuarios,
        "ordens_por_usuario": ORDENS_POR_USUARIO,
        "total_ordens": total_reqs,
        "sucessos": sucessos,
        "erros": erros,
        "taxa_sucesso_pct": round((sucessos / max(1, total_reqs)) * 100.0, 2),
        "trades_executados": trades_locais,
        "duracao_segundos": round(duracao_s, 2),
        "throughput_ordens_por_seg": throughput,
        "latencia_media_ms": round(statistics.mean(lats_sorted), 2) if lats_sorted else 0.0,
        "latencia_p50_ms": _percentile(lats_sorted, 50),
        "latencia_p95_ms": _percentile(lats_sorted, 95),
        "latencia_p99_ms": _percentile(lats_sorted, 99),
        "cpu_backend_pct": metricas_depois["system"]["cpu_percent"],
        "memoria_backend_mb": metricas_depois["system"]["memory_mb"],
        "delta_trades_servidor": metricas_depois["trades"]["executed"] - metricas_antes["trades"]["executed"],
    }


def gerar_markdown(resultados: list[dict]) -> str:
    linhas = [
        "# Relatório de Testes de Carga e Escalabilidade",
        "",
        f"- **Data de execução (UTC):** {datetime.now(timezone.utc).isoformat()}",
        f"- **Endpoint avaliado:** `{API_BASE_URL}`",
        f"- **Ordens por usuário em cada cenário:** {ORDENS_POR_USUARIO}",
        "",
        "| Cenário (Usuários) | Total Ordens | Sucesso (%) | Trades | Duração (s) | Throughput (ord/s) | Lat. Média (ms) | p50 (ms) | p95 (ms) | p99 (ms) | CPU API (%) | Memória API (MB) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in resultados:
        linhas.append(
            f"| {r['usuarios_simultaneos']} | {r['total_ordens']} | {r['taxa_sucesso_pct']}% "
            f"| {r['trades_executados']} | {r['duracao_segundos']} | {r['throughput_ordens_por_seg']} "
            f"| {r['latencia_media_ms']} | {r['latencia_p50_ms']} | {r['latencia_p95_ms']} "
            f"| {r['latencia_p99_ms']} | {r['cpu_backend_pct']}% | {r['memoria_backend_mb']} |"
        )
    linhas.append("")
    return "\n".join(linhas)


if __name__ == "__main__":
    print(f"Iniciando testes de carga contra {API_BASE_URL} ...")
    todos = []
    for n in CENARIOS:
        print(f"-> Executando cenário com {n} usuários simultâneos...")
        res = executar_cenario(n)
        todos.append(res)
        print(json.dumps(res, ensure_ascii=False))

    out_md = os.path.join("docs", "RELATORIO_TESTES.md")
    os.makedirs("docs", exist_ok=True)
    with open(out_md, "w", encoding="utf-8") as f:
        f.write(gerar_markdown(todos))
    print(f"\nRelatório salvo em {out_md}")
