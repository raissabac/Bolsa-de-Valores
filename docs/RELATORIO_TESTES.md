# Relatório de Testes de Carga e Escalabilidade

- **Data de execução (UTC):** 2026-11-29T04:24:39.260069+00:00
- **Endpoint avaliado:** `http://localhost:8000`
- **Ordens por usuário em cada cenário:** 4

| Cenário (Usuários) | Total Ordens | Sucesso (%) | Trades | Duração (s) | Throughput (ord/s) | Lat. Média (ms) | p50 (ms) | p95 (ms) | p99 (ms) | CPU API (%) | Memória API (MB) |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 5 | 20 | 100.0% | 3 | 0.71 | 28.29 | 165.29 | 170.9 | 249.73 | 250.16 | 85.5% | 84.43 |
| 20 | 80 | 100.0% | 19 | 2.94 | 27.2 | 668.09 | 661.87 | 936.5 | 1050.42 | 85.8% | 85.82 |
| 50 | 200 | 100.0% | 17 | 7.5 | 26.67 | 1656.53 | 1738.23 | 2768.02 | 3646.66 | 87.2% | 89.02 |
| 100 | 400 | 100.0% | 17 | 16.81 | 23.8 | 3241.7 | 2751.99 | 7993.39 | 11686.84 | 85.7% | 77.96 |

## Resumo da Validação Complementar

- **Testes Funcionais e de Concorrência (`pytest tests/test_functional.py tests/test_concurrency.py -v`):** 9/9 aprovados (`7.56s`), incluindo gasto duplo concorrente, idempotência sob rajada, conservação de capital sem *deadlock*, casamento Preço-Tempo com execução parcial e melhoria de preço, autorização `403`, eventos econômicos e WebSocket sequenciado.
- **Teste de Tolerância a Falhas (`python3 tests/fault_tolerance_demo.py`):** aprovado — parada isolada de `agents` sem impacto a investidores humanos e reinício controlado de `backend` com preservação integral de sessões, ordens abertas e saldo reservado no PostgreSQL.
- **Interpretação:** a manutenção de `100%` de sucesso e *throughput* estável (`23.8–28.3 ord/s`) com crescimento linear da latência evidencia o *trade-off* clássico entre **consistência forte por ativo** (`SELECT ... FOR UPDATE` nos 3 ativos listados) e tempo de fila sob alta contenção.

