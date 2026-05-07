# 2026-lang-self-hosted-pi — Project Context

This document is the single source of context for anyone (human or agent) working in
this repository. Read it before touching any code.

---

## O que este projeto é

Este repositório contém as **cinco implementações de servidor HTTP** e o **harness de
benchmark** de um estudo empírico comparando linguagens de programação em hardware
de borda (_edge_) com recursos limitados.

O estudo compara Go, Rust, Python, Node.js e .NET em um **Raspberry Pi 5 (8 GB RAM,
arm64)**, executando uma carga de trabalho realista: um servidor HTTP com operações
CRUD em SQLite. O objetivo é responder, com dados medidos, qual linguagem oferece o
melhor equilíbrio entre desempenho e consumo de memória nesse contexto.

O estudo completo (design, perguntas de pesquisa, protocolo estatístico, trabalho
relacionado) está documentado no repositório de pesquisa separado:
`woliveiras/research`, arquivo `papers/2026-lang-self-hosted-pi/study_design.md`.

---

## Perguntas de pesquisa (resumo)

| # | Pergunta |
|---|---|
| RQ1 | Qual linguagem tem menor footprint de RAM em estado idle e sob carga? |
| RQ2 | Qual linguagem oferece o melhor equilíbrio entre throughput e RAM? (métrica: `rps_per_mb = rps / ram_peak_mb`) |
| RQ3 | Qual linguagem tem menor tempo de startup e menor tamanho de binário? |
| RQ4 | Qual linguagem consome menos energia por requisição? |

A métrica-chave do estudo é **`rps_per_mb`**: requests per second dividido pelo pico de
RAM em MB. Ela operacionaliza "melhor equilíbrio" de forma mensurável e falsificável.

---

## Hipóteses declaradas (pré-registro)

Para evitar viés de confirmação, as hipóteses são declaradas antes da coleta de dados:

- **H1 (Go)**: Go terá o melhor `rps_per_mb` por combinar alta performance com baixo uso
  de memória e GC concorrente de baixa latência (pausas tipicamente abaixo de 1 ms).
- **H2 (Rust)**: Rust terá o menor footprint de RAM e maior throughput bruto.
- **H3 (Python)**: Python terá o menor throughput e maior uso de RAM (limite inferior).
- **H4 (.NET)**: .NET e Node.js ficarão entre Go/Rust e Python.

---

## Matriz de linguagens e versões

Todas as versões foram verificadas nas documentações oficiais em 07/05/2026.

| Linguagem | Versão | Framework HTTP | Driver SQLite |
|---|---|---|---|
| Go | **1.26.2** | `net/http` (stdlib) | `modernc.org/sqlite v1.50.0` (pure Go, sem CGo) |
| Rust | **1.95.0** | Axum **0.8.9** | `sqlx` com feature `sqlite` + `runtime-tokio` |
| Python | **3.13** | FastAPI **0.136.1** + granian | `sqlite3` (builtin) |
| Node.js | **24 LTS** | Fastify **5.8.5** | `better-sqlite3` (sync, native addon) |
| .NET | **10.0 LTS** | ASP.NET Core Minimal APIs + Kestrel (Native AOT) | `Microsoft.Data.Sqlite` 9.x |

### Por que essas escolhas de framework?

- **Go `net/http`**: sem framework externo — a stdlib é suficiente e elimina variáveis
  de desempenho introduzidas por frameworks.
- **Rust Axum**: framework mais adotado no ecossistema async Rust em 2026; built on Tokio.
- **Python FastAPI + granian**: FastAPI é o framework Python de maior performance no ecossistema
  maduro. `granian` substitui `uvicorn` como servidor ASGI — é implementado em Rust, 2–3×
  mais rápido que uvicorn, e é drop-in replacement sem mudança no código da aplicação. É a
  recomendação crescente da comunidade FastAPI em 2026.
- **Node.js Fastify**: ~2–3× mais rápido que Express em benchmarks; representa o
  estado da arte em Node.js HTTP.
- **.NET Minimal APIs + Native AOT**: menor overhead que MVC; Kestrel é um dos servidores HTTP
  mais rápidos do ecossistema .NET. `PublishAot=true` é uma feature nativa do .NET 10 que
  elimina o JIT em runtime, reduzindo startup time, RAM e tamanho do binário — configuração
  ideal para hardware com recursos limitados.

### Por que `modernc.org/sqlite` e não `mattn/go-sqlite3`?

`mattn/go-sqlite3` requer CGo, o que complica a cross-compilação para `linux/arm64` a
partir de macOS. `modernc.org/sqlite` é uma port pure-Go do SQLite, sem CGo, que
cross-compila trivialmente com `CGO_ENABLED=0 GOARCH=arm64 GOOS=linux`.

### Por que .NET 10 e não .NET 8?

.NET 10 é o LTS mais recente (lançado em novembro de 2025). .NET 8 ainda é suportado
até novembro de 2026, mas um estudo publicado em 2026 deve usar o LTS atual.

### Tecnologias consideradas e descartadas

As alternativas abaixo foram avaliadas explicitamente antes de iniciar a implementação.
A documentação da rejeição está aqui para evitar retrabalho e garantir reprodutibilidade.

| Linguagem | Alternativa | Decisão | Justificativa |
|---|---|---|---|
| Go | Fiber (fasthttp) | Rejeitado | 2–3× mais rápido que `net/http` em benchmarks HTTP-bound, mas muda a unidade de comparação de "runtime da linguagem" para "escolha de framework". A hipótese sobre Go é sobre o runtime, não sobre um framework de nicho. |
| Rust | actix-web | Rejeitado | Historicamente lidera rankings TechEmpower em Rust. Rejeitado porque (1) Axum é o padrão atual da comunidade e (2) o workload é SQLite-bound — o gargalo é o disco, não o HTTP layer, tornando a diferença entre frameworks marginal. |
| Python | uvicorn | Substituído por granian | Escolha original. Substituído porque granian é hoje a recomendação da comunidade FastAPI: implementado em Rust, 2–3× mais rápido sob carga, drop-in replacement sem mudança no código da aplicação. |
| Node.js | hyper-express (µWS) | Rejeitado | O servidor HTTP mais rápido em Node.js, via binding C++ de µWebSockets.js. Rejeitado porque não é Node.js idiomático — o binding C++ quebra o framing de comparação entre linguagens. Fastify é a opção mais rápida em JS puro. |
| .NET | Publish JIT padrão | Substituído por Native AOT | Plano original. Substituído porque `PublishAot=true` é feature nativa do .NET 10, elimina overhead do JIT em runtime, reduz RAM e tamanho do binário. `Microsoft.Data.Sqlite` e Minimal APIs são compatíveis com AOT. |

---

## Hardware de destino

| Spec | Valor |
|---|---|
| Modelo | Raspberry Pi 5 |
| RAM | 8 GB |
| CPU | Cortex-A76 quad-core 2.4 GHz |
| Arch | `aarch64` (`linux/arm64`) |
| Armazenamento | SD card ≥ 32 GB |
| OS | Raspberry Pi OS Lite 64-bit (Debian Bookworm) |

### Configuração do ambiente de medição

Antes de qualquer run de benchmark:

1. CPU governor: `performance` (sem throttling dinâmico)
   ```bash
   echo performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/scaling_governor
   ```
2. Swap desabilitado:
   ```bash
   sudo swapoff -a
   ```
3. Resfriamento: aguardar temperatura do core ≤ baseline + 5°C entre runs
4. Sem outros processos relevantes rodando (verificar com `htop`)

---

## Estrutura do repositório

```
2026-lang-self-hosted-pi/
├── mise.toml               # versões pinadas de todas as 5 linguagens
├── mise.lock               # committed — reprodutibilidade exata
├── Makefile                # targets de build, setup, limpeza
├── .gitignore
├── README.md               # README de usuário (quick start)
├── docs/
│   ├── README.md           # este arquivo — contexto completo do projeto
│   └── specs/              # spec-driven: contratos de implementação
│       ├── README.md       # índice de todas as specs
│       ├── _template/
│       ├── 0001-monorepo-scaffold/
│       ├── 0002-api-contract/
│       ├── 0003-sqlite-setup/
│       ├── 0004-server-go/
│       ├── 0005-server-rust/
│       ├── 0006-server-python/
│       ├── 0007-server-nodejs/
│       ├── 0008-server-dotnet/
│       └── 0009-benchmark-harness/
├── servers/
│   ├── go/                 # Go: net/http + modernc.org/sqlite
│   ├── rust/               # Rust: Axum + sqlx
│   ├── python/             # Python: FastAPI + granian
│   ├── nodejs/             # Node.js: Fastify + better-sqlite3
│   └── dotnet/             # .NET 10: ASP.NET Core Minimal APIs (Native AOT)
├── benchmark/
│   ├── benchmark.py        # orquestrador principal
│   ├── setup_db.py         # cria e popula data/benchmark.db
│   └── wrk_post.lua        # script Lua para wrk (POST /items)
└── data/
    └── .gitkeep            # diretório versionado; CSV e DB ignorados
```

---

## API Contract (resumo executivo)

Todos os 5 servidores implementam **exatamente** os mesmos 4 endpoints. Qualquer
divergência invalida a comparação. O contrato completo está em
[`docs/specs/0002-api-contract/spec.md`](specs/0002-api-contract/spec.md).

### Endpoints

| Method | Path | Status de sucesso | Body de sucesso |
|---|---|---|---|
| `GET` | `/items` | 200 | `[{id, name, created_at}, …]` — `[]` se vazio |
| `GET` | `/items/:id` | 200 | `{id, name, created_at}` |
| `GET` | `/items/:id` (not found) | 404 | `{"error": "not found"}` |
| `POST` | `/items` | 201 | `{id, name, created_at}` |
| `POST` | `/items` (sem `name`) | 400 | `{"error": "name is required"}` |
| `DELETE` | `/items/:id` | 204 | (sem body) |
| `DELETE` | `/items/:id` (not found) | 404 | `{"error": "not found"}` |

### Schema SQLite

```sql
CREATE TABLE IF NOT EXISTS items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL,
    created_at TEXT    NOT NULL   -- ISO-8601 UTC: "2026-01-01T00:00:00Z"
);
```

### Configuração via environment variables

| Variável | Padrão | Descrição |
|---|---|---|
| `PORT` | `8080` | Porta TCP |
| `DB_PATH` | `../../data/benchmark.db` | Caminho para o arquivo SQLite |

### Restrições importantes

- **Single-process**: nenhum servidor pode fazer fork ou usar múltiplos workers.
  Python usa `uvicorn --workers 1`. Node.js não usa `cluster`.
- **Sem pré-carregamento**: nenhum servidor carrega todas as linhas em memória na
  inicialização. Cada requisição faz query ao banco.
- **Sem autenticação ou rate limiting**: o objetivo é medir a performance do servidor
  em si, sem overhead de middleware.

---

## Protocolo de benchmark (resumo executivo)

O protocolo completo está em
[`docs/specs/0009-benchmark-harness/spec.md`](specs/0009-benchmark-harness/spec.md).

### Parâmetros do wrk

```bash
wrk -t4 -c50 -d30s -L --script benchmark/wrk_post.lua http://localhost:8080/items
```

- 4 threads, 50 conexões concorrentes, 30 segundos por run
- `-L`: latency histogram (percentis p50, p75, p90, p99)
- Lua script: `POST /items` com body `{"name":"bench-item"}`

### Número de runs

- **N = 30** runs medidos por servidor (descartando 3 warmup)
- Ordem dos servidores **randomizada** a cada repetição (evita position bias)
- Cooldown térmico entre runs (idle até temp ≤ baseline + 5°C)

### Métricas coletadas por run

| Métrica | Como medir |
|---|---|
| RPS | parse do stdout do wrk |
| Latência (p50–p99) | parse do stdout do wrk |
| RAM peak (MB) | polling `/proc/<pid>/status` a cada 100 ms; máximo do RSS |
| CPU médio (%) | `/proc/<pid>/stat` durante a janela do wrk |
| Startup time (s) | wall-clock: `subprocess.Popen` → primeiro `GET /items` com 200 |
| Binary size (bytes) | `os.path.getsize()` antes do run |
| `rps_per_mb` | derivado: `rps / ram_peak_mb` |

### CSV de saída

O harness escreve append por run em `data/benchmarks.csv` com 20 colunas:

```
run_id, language, run_number, is_warmup,
rps, p50_ms, p75_ms, p90_ms, p99_ms, errors,
ram_peak_mb, cpu_avg_pct,
startup_s, binary_size_bytes,
rps_per_mb,
cpu_governor, swap_mb, pi_model, kernel_version,
timestamp_utc
```

---

## Tooling

### mise — gerenciamento de versões

`mise` pina as versões de todas as linguagens no arquivo `mise.toml` na raiz. O
`mise.lock` é commitado para garantir reprodutibilidade exata.

```toml
[tools]
go     = "1.26.2"
rust   = "1.95.0"
python = "3.13"
node   = "24"
dotnet = "10"
```

**Instalação:**
```bash
curl https://mise.run | sh
mise install
```

**Nota para o Pi:** o plugin de .NET do mise pode não suportar `linux/arm64`
nativamente. Se necessário, usar o script oficial:
```bash
curl -sSL https://dot.net/v1/dotnet-install.sh | bash -s -- --channel 10.0
```

### make — task runner

Sem dependências além das linguagens. Funciona em macOS (dev), Pi (medição), e CI.

| Target | O que faz |
|---|---|
| `make build-all` | Compila os 5 servidores em sequência |
| `make build-go` | `CGO_ENABLED=0 GOARCH=arm64 GOOS=linux go build` |
| `make build-rust` | `cargo build --release --target aarch64-unknown-linux-gnu` |
| `make build-python` | Cria `.venv` + `pip install -r requirements.txt` |
| `make build-nodejs` | `npm ci` |
| `make build-dotnet` | `dotnet publish -r linux-arm64 --self-contained` |
| `make setup-db` | Cria e popula `data/benchmark.db` com 1000 rows |
| `make clean` | Remove binários e `data/benchmark.db` |
| `make check-env` | Valida que `wrk`, `python3` e toolchains estão no `$PATH` |

### CI (GitHub Actions)

O workflow `.github/workflows/build.yml` roda `mise install` + `make build-all` em
cada push e PR. Não executa o benchmark (requer o Pi físico).

---

## Ordem de implementação (dependency graph)

```
0001 (scaffold) ──────────────────────────────────────── prerequisito geral
0002 (api-contract) ──────────────────────────────────── contrato compartilhado
    │
    └─── 0003 (sqlite-setup) ─────────────────────────── shared DB
             │
             ├─── 0004 (server-go)     ─────────────────┐
             ├─── 0005 (server-rust)   ─────────────────┤
             ├─── 0006 (server-python) ─────────────────┼─── 0009 (benchmark-harness)
             ├─── 0007 (server-nodejs) ─────────────────┤
             └─── 0008 (server-dotnet) ─────────────────┘
```

Specs 0004–0008 são independentes entre si e podem ser implementadas em paralelo.

---

## Decisões de design (para contexto de agentes)

### Por que single-process em todos os servidores?

Para comparar as linguagens de forma justa, cada servidor deve usar exatamente um
processo. Múltiplos workers ou processos forkeados amplificam o consumo de RAM
proporcionalmente ao número de workers, tornando a comparação dependente da
configuração em vez das características da linguagem.

### Por que SQLite e não PostgreSQL?

O estudo foca em hardware embarcado/edge onde um banco de dados externo pode não estar
disponível. SQLite embutido é o caso de uso real. Além disso, elimina a variável de
latência de rede para o banco.

### Por que pré-popular com 1000 rows?

1000 rows é suficiente para que o `GET /items` retorne um payload não-trivial (~50 KB
JSON), exercitando serialização. É pequeno o suficiente para não distorcer o tempo de
startup ou consumo de RAM.

### Por que `rps_per_mb` como métrica principal?

Throughput bruto (RPS) favorece linguagens com maior uso de RAM (mais cache, buffers,
pre-alocação). RAM footprint puro favorece linguagens com menor throughput. `rps_per_mb`
captura o trade-off em uma única dimensão e é diretamente relevante para decidir qual
linguagem usar num Pi com 8 GB compartilhados entre múltiplos serviços.

### Por que wrk e não k6 ou ab?

`wrk` está disponível como pacote nativo no Pi OS, gera carga eficiente com poucos
recursos do cliente, e o suporte a scripts Lua permite POST com body JSON sem overhead
de configuração. `k6` introduziria dependência de runtime JavaScript no cliente de
carga.

---

## O que NÃO está neste repositório

- Análise estatística dos dados (R/Python scripts no repositório de pesquisa)
- O paper LaTeX (em `woliveiras/research/papers/2026-lang-self-hosted-pi/`)
- Dados medidos (`data/*.csv` e `data/*.db` são gitignored — coletados no Pi)
- Scripts de provisionamento do Pi OS

---

## Links para specs

| Spec | Descrição |
|---|---|
| [0001 — Monorepo Scaffold](specs/0001-monorepo-scaffold/spec.md) | mise, Makefile, .gitignore, CI |
| [0002 — API Contract](specs/0002-api-contract/spec.md) | Contrato HTTP completo (todos os servidores) |
| [0003 — SQLite Setup](specs/0003-sqlite-setup/spec.md) | setup_db.py, schema, 1000 seed rows |
| [0004 — Server: Go](specs/0004-server-go/spec.md) | net/http + modernc.org/sqlite |
| [0005 — Server: Rust](specs/0005-server-rust/spec.md) | Axum 0.8.9 + sqlx |
| [0006 — Server: Python](specs/0006-server-python/spec.md) | FastAPI + uvicorn single worker |
| [0007 — Server: Node.js](specs/0007-server-nodejs/spec.md) | Fastify 5 + better-sqlite3 |
| [0008 — Server: .NET](specs/0008-server-dotnet/spec.md) | ASP.NET Core 10 Minimal APIs + Kestrel |
| [0009 — Benchmark Harness](specs/0009-benchmark-harness/spec.md) | benchmark.py, wrk, CSV schema |
