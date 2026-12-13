# ForgeRouter — Documentação completa

> **Status:** Publicado no repositório (`docs/documentacao-forgerouter.md`) — versão 1.0.0, 13/12/2026.
> **Versão do documento:** 1.0.0 — 13/12/2026
> **Versão do produto documentada:** ForgeRouter **0.1.8** (arquivo `VERSION` do repositório; painel em `forgerouter.darckware.net` também exibe v0.1.8)
> **Repositório consultado:** `darckware/forgerouter`, commit `f4c3244` (lido em 13/12/2026)
> **Painel consultado:** `forgerouter.darckware.net`, acesso como "Lia Agente", em 11/12/2026 (mapeamento completo) e 13/12/2026 (capturas de tela)
> **Licença:** Mozilla Public License 2.0 (MPL-2.0)
> **Autor do produto:** Marcelo D. Ferreira (Darckware)

Esta documentação foi escrita a partir de evidências verificadas: o código e os documentos do repositório, a página pública do produto e o painel real em operação. Tudo o que não pôde ser confirmado está marcado como **pendente** na seção 12 — nada foi inventado.

---

## Controle de versões

| Versão | Data | Autor | Descrição |
|---|---|---|---|
| 1.0.0 | 13/12/2026 | Marcelo Darck (Darckware) | Publicação inicial: documentação completa elaborada a partir do repositório e do painel real. |

---

## 1. Visão geral

O ForgeRouter é um **gateway de LLMs auto-hospedado** (*self-hosted LLM gateway*) da Darckware. Ele fica na frente de um conjunto de provedores de modelos de linguagem e expõe todos eles como **uma única API**, para que um agente de IA não dependa de um único provedor.

> "Route every request to the best available model." — página pública do produto

### O que ele faz

- **Roteia chat completions e embeddings entre vários provedores** — modelos locais via Ollama, provedores por chave de API (Groq, OpenRouter, Mistral e outros) e planos de assinatura via OAuth ou chave de API (Claude Code, Codex, Antigravity, Z.ai, DeepSeek, xAI Grok, Nous Portal).
- **Seleciona por saúde**: antes de rotear, verifica quais modelos estão saudáveis; modelos com problema não recebem tráfego.
- **Fallback automático**: se um provedor falha ou atinge o limite do plano gratuito, a requisição desce a cadeia de alternativas sem que o cliente perceba.
- **Roteamento por demanda**: classifica cada pedido (simples, padrão, complexo, raciocínio, visão, áudio, código) e envia cada tipo de tarefa para o modelo adequado — trabalho pequeno vai para modelo pequeno, preservando as cotas gratuitas dos modelos grandes.
- **Uma API compatível com OpenAI**, mais um tradutor para a Anthropic Messages API e outro para a OpenAI Responses API — os três protocolos compartilham o mesmo pipeline de roteamento, fallback e saúde, com streaming incremental de ponta a ponta.
- **Painel administrativo embutido** para gerenciar provedores, agentes, roteamento e uso — sem necessidade de outro serviço.

### Para que serve, em uma frase

Um agente de IA aponta para o ForgeRouter em vez de apontar para um provedor só; o ForgeRouter escolhe o melhor modelo saudável disponível para cada pedido e, se algo falhar, tenta o próximo — para que uma queda de provedor ou um limite de plano gratuito nunca derrube uma requisição.

### Origem

O ForgeRouter foi construído para o ecossistema Hermes (a documentação canônica para agentes está em `CLAUDE.md` no repositório), mas **não depende de nenhum fornecedor específico**: funciona como um gateway genérico de LLM em qualquer instalação (ver `INSTALL.md` para o modo standalone).

### Página pública

A página pública em `https://forgerouter.darckware.net` apresenta o produto em três pontos:

| Destaque | Descrição |
|---|---|
| **One OpenAI-compatible API** | Um único endpoint `/v1` roteando entre Ollama local, Groq, OpenRouter e Mistral. |
| **Health-based routing** | Probes reais de chat detectam falhas silenciosas — modelos não saudáveis nunca recebem tráfego. |
| **Automatic fallback** | Falhas descem a cadeia de tiers; modelos com rate limit esfriam e voltam. |

Rodapé da página: `ForgeRouter · /v1/chat/completions · providers → health → tiers → fallback`.

### Marca

- **Logomarca:** hexágono facetado com três setas divergentes (ciano/azul/roxo), wordmark "ForgeRouter" e assinatura **"AI MODEL ROUTING & ORCHESTRATION"**.
- **Slogan:** "Conecte. Distribua. Otimize."
- **Arquivos oficiais:** pasta `assets/` do repositório (`logo.svg`, `logo-dark.png`, `logo-light.png`, `symbol.png`, `symbol-white.png`, `symbol-black.png`, `login-dark.svg`, `login-light.svg`). Cópia local em `~/workspace/darckware/forgerouter-brand/`.
- **Identidade visual:** documentada em `DESIGN.md` (v3.2) — superfícies azul-marinho escuras (`#0b1020` / `#111827`), acentos violeta (`#7c3aed`), ciano (`#06b6d4`) e azul (`#2563eb`), tipografia Space Grotesk (títulos) e Inter (texto).
- **Regra:** usar somente os arquivos oficiais da marca. Não criar nem redesenhar a logomarca.

---

## 2. Arquitetura

### Fluxo de uma requisição

```text
Cliente (OpenAI SDK, Claude Code, Codex CLI, curl, ...)
        │
        ▼
 POST /v1/chat/completions · /v1/messages · /v1/responses · /v1/embeddings
        │              (traduzido para Chat Completions e de volta)
        ▼
 Carrega o registro de provedores (PostgreSQL, com fallback YAML)
        │
        ▼
 Classifica a demanda (auto/simple/standard/complex/reasoning/vision/audio/code)
        │
        ▼
 Infere a capability → filtra candidatos saudáveis/habilitados → ordena
 por cadeia de demanda, tier e score dinâmico
        │
        ▼
 Compactação de contexto (sem perda) → truncamento (opcional, com perda) →
 tenta os candidatos em ordem
        │
        ├─ sucesso ───────────► resposta enviada/transmitida ao cliente
        │
        └─ falha ── registra route event, marca como não saudável ── tenta o próximo
                                                                       │
                                                        todos falharam ┴─► 502 all_providers_failed
```

### Componentes

| Camada | Tecnologia |
|---|---|
| Backend | Python 3.11+, FastAPI, Uvicorn |
| Persistência | PostgreSQL (schema `ai_router`, acesso via `psycopg`) |
| Frontend / Painel | React, TypeScript, Vite (servido de `frontend/dist`) |
| Contagem de tokens | `tiktoken` (`cl100k_base`) |
| Testes | `pytest` (40 arquivos de teste, sem banco ou provedores reais) |
| Containerização | Docker, Docker Compose |
| Runtime WASM | `wasmtime` (isolamento de execução) |

### Módulos principais (`app/`)

| Módulo | Responsabilidade |
|---|---|
| `main.py` | Aplicação FastAPI: rotas `/v1/*`, `/auth/*`, `/admin/*` |
| `registry.py` | Registro de provedores (banco + fallback YAML), readiness |
| `demand.py` | Classificação de demanda (`auto`/`code`/`vision`/…) |
| `ranking.py` | Ordenação de candidatos (tier, score dinâmico) |
| `routing_state.py` | Circuit breaker, sticky routing, cache de performance (em memória) |
| `normalize.py` | Compactação e truncamento de contexto |
| `pricing.py` | Estimativa de custo de referência |
| `health_watchdog.py` | Rescans automáticos em segundo plano |
| `storage.py` | Todo o acesso ao PostgreSQL (SQL puro via `psycopg`) |
| `deploy_config.py` | Escreve configuração/chave em agentes externos |
| `providers/` | Clientes por provedor/plano (`openai_compatible`, `anthropic_compatible`, `claude_code`, `codex`, `antigravity`, `zai`, `deepseek_web`, `xai_grok`, `plans`) |
| `validation/` | Scanner de saúde e classificação (`scanner.py`, `health.py`, `context_probe.py`) |
| `mcp_server.py` | Servidor MCP montado em `/mcp` |

### Banco de dados

- **PostgreSQL, schema `ai_router`**, gerenciado pelo ecossistema Foundation em deploys integrados ou pelo próprio container no modo standalone.
- **Não há ferramenta de migração**: o schema vive em `db/*.sql` — arquivos numerados (001 a 054 no commit consultado), aplicados manualmente e em ordem.
- **Tabelas principais:** `providers`, `models`, `provider_health` (histórico append-only), `route_events` (uma linha por tentativa de provedor, com atribuição ao agente), `usage_monthly` (consolidado mensal por agente), `agents`, `agent_models`, `users` + `sessions` (login do painel), `subscription_catalog`, `settings`.
- **Detalhe:** `providers` tem `access_type` (`subscription`/`api_key`/`local`), `cost_type` (`free`/`paid`), `api_format` (`openai`/`anthropic`) e `auth_config` (JSONB). Os modelos são unidos por `public_id` (ex.: `local/qwen2.5:1.5b`), que precisa ser igual ao `id` em `config/providers.yaml`.
- **Falha de banco nunca derruba o roteamento**: toda chamada de persistência no caminho da requisição é protegida por try/except, com fallback para YAML quando o banco está indisponível.

### Arquivos de configuração e dados

| Arquivo/pasta | Papel |
|---|---|
| `config/providers.yaml` | Registro de fallback (usado sem banco de dados) |
| `config/model_catalog.json` | Registro canônico de janelas de contexto por modelo (chaveado por modelo canônico, cobrindo todos os aliases) |
| `config/model_pricing*.json` | Catálogos de preços (vendado/LiteLLM, ao vivo e overrides manuais) |
| `config/model_context_discovered.json` | Janelas de contexto descobertas por sonda ativa |
| `db/*.sql` | Migrações numeradas do schema |
| `docs/` | PRD, especificação, decisão de banco, manual do operador e referências de assinatura |
| `scripts/` | Build, scan de saúde, sync de preços, keepalive de assinaturas, login OAuth |
| `tests/` | Suíte pytest (FastAPI `TestClient`, tudo mockado) |

---

## 3. Instalação e configuração

### Pré-requisitos

- Docker e Docker Compose.
- Opcional: Ollama rodando localmente, para fallback com modelo local.
- Todo o resto (Python 3.11+, dependências, Node/Vite) já vem embutido na imagem Docker — não é preciso runtime Python/Node no host para rodar o serviço.

### Instalação standalone (script)

```bash
git clone https://github.com/darckware/forgerouter.git
cd forgerouter
./scripts/install_standalone.sh
```

O script cria o `.env` a partir de `.env.example` (se não existir), gera senhas aleatórias de banco, sobe o PostgreSQL, aplica o schema, constrói a imagem e inicia o ForgeRouter. É seguro rodar de novo — cada passo é idempotente. Verificação:

```bash
curl http://127.0.0.1:2100/health
# {"status":"ok","version":"0.1.0","git_sha":"<commit>"}
```

O painel fica em `http://127.0.0.1:2100/` — o login padrão da instalação standalone é `admin` / `admin`, com troca de senha obrigatória no primeiro acesso.

> **Atenção:** o login padrão `admin`/`admin` vale para a instalação standalone a partir do repositório. A instância em produção (`forgerouter.darckware.net`) usa seus próprios usuários — não usar essas credenciais nela.

### Instalação manual (passo a passo)

1. Copiar o arquivo de ambiente: `cp .env.example .env` e definir `POSTGRES_PASSWORD` e `PROXYROUTER_PASSWORD` com valores aleatórios reais. Adicionar as variáveis `<PROVEDOR>_API_KEY` desejadas (tudo também pode ser configurado depois pelo painel).
2. Subir o PostgreSQL: `docker compose -f docker-compose.standalone.yml up -d postgres` e aguardar ficar saudável (`pg_isready`).
3. Criar o papel da aplicação (`proxyrouter_user`) antes das migrações, pois `db/001_initial.sql` cria o schema com autorização dele.
4. Aplicar o schema — todos os arquivos numerados em `db/`, em ordem.
5. Construir e iniciar: `./scripts/build.sh` e `docker compose -f docker-compose.standalone.yml up -d forgerouter`.

### Modos de deploy (Docker Compose)

| Arquivo | Cenário |
|---|---|
| `docker-compose.yml` | Integrado ao ecossistema Hermes/Foundation: rede Docker externa (`foundation_network`), PostgreSQL já provisionado, mounts para reiniciar agentes irmãos via systemd/D-Bus do host |
| `docker-compose.local.yml` | Igual ao anterior, com `network_mode: host`, para alcançar um Ollama local em `127.0.0.1:11434` |
| `docker-compose.standalone.yml` | Instalação standalone: PostgreSQL embutido, sem dependência de rede externa ou de mounts systemd/D-Bus |

O serviço escuta na porta **2100**. Sempre usar `./scripts/build.sh`, e não um `docker compose build` simples: ele grava o commit atual na imagem (exposto em `GET /health`) e marca a imagem como `forgerouter:<VERSION>` + `forgerouter:latest`.

### Variáveis de ambiente (`.env`)

O comportamento do roteador é ajustado por poucas variáveis; o registro de provedores/modelos/agentes vive no PostgreSQL e é gerenciado em tempo de execução pelo painel ou pelos endpoints `/admin/*` — o `.env` só precisa de credenciais, não do registro.

| Variável | Obrigatória | Descrição |
|---|---|---|
| `DATABASE_URL` | Sim | String de conexão do PostgreSQL |
| `DATABASE_CONNECT_TIMEOUT` | Não | Timeout de conexão em segundos (padrão `5`) |
| `POSTGRES_HOST` / `POSTGRES_PORT` / `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Somente standalone | Credenciais do container Postgres embutido |
| `PROXYROUTER_PASSWORD` | Somente standalone | Senha do papel restrito `proxyrouter_user`, usado pelo serviço para conectar ao banco |
| `<PROVEDOR>_API_KEY` (ex.: `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `MISTRAL_API_KEY`, `GEMINI_API_KEY`) | Não | Chaves por provedor — só para os provedores habilitados, conforme o `api_key_env` de cada um em `config/providers.yaml` |
| `FORGEHUB_SSO_SECRET` | Não | Segredo compartilhado opcional para SSO confiável de uma aplicação parceira (servidor a servidor) |
| `AUTO_INCLUDE_MIN_HEALTHY` | Não | Mínimo de candidatos saudáveis antes de modelos degradados por falha de runtime voltarem como reserva de último recurso (padrão `3`) |
| `BREAKER_THRESHOLD` | Não | Falhas consecutivas de um provedor antes do circuit breaker abrir (padrão `4`) |
| `BREAKER_COOLDOWN_SECONDS` | Não | Tempo que um breaker aberto fica aberto antes da sonda de meio-aberto (padrão `120`) |
| `STICKY_TTL_SECONDS` | Não | Tempo que o último modelo bem-sucedido de um agente para uma demanda fica "grudado" (padrão `600`; `0` desliga) |
| `ENABLE_PAID_FALLBACK` / `REDACT_SECRETS` / `LOG_PROMPTS` | Não | Flags de segurança/log em `.env.example` |
| `RECAPTCHA_SECRET_KEY` | Não | Chave secreta do reCAPTCHA v2 do login (vazio = recurso desligado, fail-open) |
| `APP_ENV` | Não | Controla a documentação interativa: `/docs`, `/redoc` e `/openapi.json` só são habilitados quando é `development`/`dev`/`homolog`/`homologacao`/`staging`; qualquer outro valor desabilita os três |

### Backup

Os dados do Postgres embutido vivem no volume nomeado `forgerouter_postgres_data`. Backup como qualquer diretório de dados Postgres, por exemplo com `pg_dump` dentro do container (`pg_dump -U forgerouter_user forgerouter > backup.sql`).

---

## 4. Provedores e modelos

### Tipos de acesso

| Tipo (`access_type`) | Como autentica | Exemplos |
|---|---|---|
| `api_key` | Chave de API do provedor (variável `<PROVEDOR>_API_KEY` ou cadastro no painel) | Groq, OpenRouter, Mistral, NVIDIA NIM, Cohere, Gemini Studio |
| `subscription` | Assinatura via OAuth (token resolvido dos arquivos de login da CLI no host) ou chave paga | Claude Code, Codex, Antigravity, Z.ai, DeepSeek, xAI Grok |
| `local` | Sem chave — modelo rodando na própria máquina | Ollama (`http://127.0.0.1:11434/v1`) |

### Classificação de custo (`cost_type`)

Cada modelo é classificado como **free** (gratuito), **paid** (pago) ou **local**. O painel mostra essa classificação por agente (ex.: `free 39 · paid 8 · local 0`). O ForgeRouter foi construído em torno do roteamento por tiers gratuitos — o custo real cobrado é quase sempre zero — e estima um **custo de referência** (o que a requisição custaria nas tarifas comerciais públicas de um modelo equivalente), apenas como métrica de custo de oportunidade, nunca como cobrança.

### Provedores com suporte nativo e presets

Tabela do README do repositório (commit consultado). "Obter chave" indica onde conseguir a credencial no site oficial de cada provedor.

| Provedor | Acesso | Base URL |
|---|---|---|
| Groq | `api_key` (Free) | `https://api.groq.com/openai/v1` |
| Cerebras | `api_key` (Free) | `https://api.cerebras.ai/v1` |
| SambaNova Cloud | `api_key` (Free) | `https://api.sambanova.ai/v1` |
| Google Gemini Studio | `api_key` (Free) | `https://generativelanguage.googleapis.com/v1beta/openai` |
| GitHub Models | `api_key` (Free) | `https://models.github.ai/inference` |
| Hugging Face | `api_key` (Free) | `https://api-inference.huggingface.co/v1` |
| ModelScope (Aliyun) | `api_key` (Free) | `https://api-inference.modelscope.cn/v1` |
| SiliconFlow (SiliconCloud) | `api_key` (Free) | `https://api.siliconflow.cn/v1` |
| Together AI | `api_key` (Free/Paid) | `https://api.together.xyz/v1` |
| Fireworks AI | `api_key` (Free/Paid) | `https://api.fireworks.ai/inference/v1` |
| Hyperbolic | `api_key` (Free/Paid) | `https://api.hyperbolic.xyz/v1` |
| DeepInfra | `api_key` (Free/Paid) | `https://api.deepinfra.com/v1/openai` |
| OVHcloud AI Endpoints | `api_key` (Free) | `https://oai.endpoints.kepler.ai.cloud.ovh.net/v1` |
| Novita AI | `api_key` (Free/Paid) | `https://api.novita.ai/openai/v1` |
| Pollinations.ai | `api_key` (Free/Open) | `https://text.pollinations.ai/openai` |
| Mistral AI | `api_key` (Free/Paid) | `https://api.mistral.ai/v1` |
| Cohere | `api_key` (Free/Trial) | `https://api.cohere.ai/compatibility/v1` |
| Cloudflare Workers AI | `api_key` (Free) | `https://api.cloudflare.com/.../ai/v1` |
| OpenRouter | `api_key` (Free/Paid) | `https://openrouter.ai/api/v1` |
| NVIDIA NIM | `api_key` (Free Credits) | `https://integrate.api.nvidia.com/v1` |
| Claude Code | `subscription` (OAuth) | Handler dedicado / Anthropic |
| Google Antigravity | `subscription` (OAuth) | Handler dedicado / Cloud API |
| OpenAI Codex | `subscription` (OAuth) | Handler dedicado / Codex |
| Z.ai (Zhipu GLM) | `subscription` / `api_key` | `https://api.z.ai/api/coding/paas/v4` |
| Ollama Local | `local` | `http://127.0.0.1:11434/v1` |

### Planos de assinatura (OAuth)

Os planos de assinatura não usam chave estática no `.env`: cada handler lê o token OAuth já mantido pela CLI correspondente no host:

| Plano | Arquivo de login no host |
|---|---|
| OpenAI Codex | `~/.codex/auth.json` (CLI `codex` logada) |
| Claude Code | `~/.claude/.credentials.json` (CLI `claude` autenticada) |
| Google Antigravity | `~/.gemini/antigravity-cli` (CLI `agy` logada na conta Google) |
| Z.ai | `~/.zai` (também aceita chave paga como alternativa ao OAuth) |
| DeepSeek | `~/.deepseek` |
| xAI Grok | `~/.xai/auth.json` (login e renovação feitos pelo próprio ForgeRouter — mount com escrita) |
| Nous Portal | Chave de API estática colada no painel (não há OAuth público para apps terceiros; exige crédito pré-pago na conta) |

Para habilitar um plano no painel: selecionar o plano, deixar o campo de chave vazio (a autenticação é resolvida do arquivo montado), clicar em **"Detect models"** e salvar.

**Keepalive:** tokens OAuth expiram se as CLIs ficarem ociosas. O ForgeRouter os exercita a cada requisição roteada e no scan de saúde periódico; além disso, o script `scripts/keepalive_subscriptions.sh` pode rodar via cron no host a cada 30 minutos (`codex doctor`, `claude -p "ping"`, `agy models`) para manter as contas ativas mesmo sem tráfego.

### Cadastro de provedores

O cadastro é feito pela página **Routing** do painel (ver pendência na seção 12 — essa página não estava alcançável na instância em produção em 11/12/2026): **Add provider → discover-models** (importa o catálogo `/models` do provedor, infere capabilities e escaneia) → **Save → Validate**. Por padrão, só modelos gratuitos são importados.

### Meta-roteadores bloqueados

Modelos que agem como meta-roteadores (ex.: `openrouter/auto`, `openrouter/free`, `kilo-auto/*`, `pareto-code`, `fusion`) são **automaticamente excluídos e bloqueados**, para preservar o controle estrito do ForgeRouter sobre latência, saúde e fidelidade do roteamento. **Nunca cadastre modelos de roteamento (`forgerouter/*` não é modelo de provedor — são os modelos virtuais de demanda, ver seção 6).**

### Registro de provedores e fallback YAML

- A fonte de verdade do registro é o PostgreSQL (`ai_router.providers` + `ai_router.models`), gerenciado pelo painel e pelos endpoints de CRUD.
- Se o banco estiver inacessível ou vazio, o arquivo `config/providers.yaml` é usado automaticamente como fallback — o roteamento nunca para por causa do banco.
- Cada modelo do registro tem: `id` público (ex.: `groq/llama-3.1-8b-instant`), `provider_model`, `capabilities` (ex.: `text`, `tool_call`, `vision`, `audio`, `code`, `reasoning`, `embedding`), `enabled` e `healthy`.
- O endpoint de readiness (`GET /admin/providers/readiness`) informa apenas os nomes das variáveis de ambiente e um booleano "configurado" — nunca o valor da chave.

---

## 5. Saúde, scan e fallback

### O scanner de saúde

O scanner envia uma **chat completion real** para cada modelo habilitado e classifica a resposta. Ele detecta também **falhas silenciosas**: respostas HTTP 200 com conteúdo vazio ou com texto de erro de quota/cobrança/autenticação no corpo — não apenas erros de conexão.

- Um scan completo roda **assim que o serviço inicia**.
- Um **watchdog em segundo plano** verifica a cada 60 segundos e dispara um rescan automático (limitado a no máximo um a cada 5 minutos) quando o pool de modelos saudáveis cai abaixo de um mínimo.
- Scans em lote para cron: `scripts/health_scan_sync.py --percent 20` escaneia uma porcentagem do pool por execução, para não queimar cotas gratuitas com cadência alta.

### Estado observado na instância em produção (11/12/2026)

> Estes números são um retrato daquela data — o pool muda a cada scan. Não usar como estado atual.

- Resumo do scan: **7/29 provedores · 65/322 modelos saudáveis**.
- Por provedor (saudáveis/total): openai-codex 8/8, nvidia 16/33, cohere 11/39, gemini_studio 10/70, mistral 10/51, openrouter 9/15, groq 1/3.
- Provedores com 0 modelos saudáveis no scan: claude-code 0/4, google-antigravity 0/20, cerebras 0/3, Kilo 0/16, novita 0/45, zai_api 0/13, llm7 0/2.
- Erros/desabilitados observados: cloudflare `http_405`; github-models `JSONDecodeError`; opencode zen com chave expirada; sambanova `no_free_models_found`; Empero com endpoint offline; ollama `ConnectTimeout`; desabilitados: deepinfra, fireworks, huggingface, hyperbolic, modelscope, ovhcloud, pollinations, siliconflow, together.
- Na tela My Agents em 13/12/2026, a maioria dos agentes exibia **43/47 healthy**; Lara e Maia exibiam **42/45 healthy**.

### Cooldowns e recuperação

| Situação | Comportamento |
|---|---|
| Falha de runtime (429, timeout, 5xx durante requisição real) | O modelo sai do roteamento por **10 minutos** — ou pelo `Retry-After` que o provedor enviar (limite de 6h). Depois volta sozinho. |
| Falha dura (401/404, veredito do scanner) | Só volta com rescan — botão **Refresh** ou `POST /admin/providers/rescan`. |
| Modelo desligado manualmente (`manual_off`) | Desmarcar um modelo no editor do provedor é **permanente** — Refresh/Resync nunca o religam. É preciso religar à mão. |
| Modelo desligado automaticamente por veredito de saúde | Continua sendo escaneado pelo Refresh e **religa sozinho** quando recupera. |
| Saúde | Histórico append-only em `ai_router.provider_health`. |

### Inteligência de roteamento (em memória)

Tudo abaixo é estado **em memória** — zera no restart e se repovoa com o tráfego. Deprioriza, nunca exclui o último recurso.

- **Circuit breaker por provedor:** `BREAKER_THRESHOLD` (padrão 4) falhas consecutivas abrem o breaker por `BREAKER_COOLDOWN_SECONDS` (padrão 120s); provedores com breaker aberto vão para o fim da fila; depois entram em meio-aberto (uma sonda; nova falha reabre).
- **Sticky routing:** o último modelo que respondeu com sucesso para aquele agente + demanda vai primeiro por `STICKY_TTL_SECONDS` (padrão 600s) — preserva o cache de prompt do provedor.
- **Score dinâmico:** combina o rank estático de inteligência do modelo com taxa de sucesso recente e latência (mapa de performance com cache de 60s, alimentado por `route_events`).
- **Regra de auto-inclusão:** quando os candidatos saudáveis que conseguem atender o pedido caem abaixo de `AUTO_INCLUDE_MIN_HEALTHY` (padrão 3), modelos degradados **apenas por falhas de runtime** voltam imediatamente como reservas de último recurso, no fim da fila. Falhas duras (auth, not found, vereditos do scanner) nunca são readmitidas.

### Fallback na prática

Os candidatos são tentados em ordem. Um `model` específico na requisição é uma **preferência, não um filtro exclusivo** — ele vai primeiro e o restante do pool saudável fica como fallback automático (um 429 no modelo pedido nunca para o chamador). Qualquer HTTP ≥ 400 ou exceção registra um route event, persiste uma linha de saúde "não saudável" para o modelo e passa para o próximo candidato. Só quando **todos** os candidatos falham a resposta é `502 all_providers_failed`.

Uma vez que o provedor começa a transmitir (streaming), uma falha no meio do stream não pode mais fazer failover para outro candidato — o stream apenas termina mais cedo; os tradutores ainda fecham os eventos terminais do protocolo do cliente.

---

## 6. Tiers e roteamento por tarefa (task map)

### Tiers (prioridade)

- **Tier 1 = prioridade mais alta**; o Ollama local é **tier 4, o fallback de último recurso**.
- Dentro de cada demanda, os candidatos são ordenados pela cadeia da demanda, depois por tier crescente e pelo score dinâmico.

### Modelos virtuais (classes de demanda)

Os modelos virtuais `forgerouter/*` são expostos em `GET /v1/models`. Eles não são modelos de provedor — são classes de demanda que o roteador resolve para uma cadeia ordenada de modelos concretos.

| Modelo virtual | Serve para |
|---|---|
| `forgerouter/auto` | Classifica cada pedido e roteia sozinho (recomendado) |
| `forgerouter/simple` | Trabalho utilitário curto: títulos, extração, compressão, sim/não |
| `forgerouter/standard` | Chat do dia a dia, resumos, tool calls |
| `forgerouter/complex` | Contexto longo, trabalho multi-etapa |
| `forgerouter/reasoning` | Análise profunda, passo a passo |
| `forgerouter/vision` | Pedidos com imagem (só modelos com a capability) |
| `forgerouter/audio` | Trabalho de áudio (só modelos com a capability) |
| `forgerouter/code` | Geração/edição de código (só modelos com a capability) — **somente quando pedido explicitamente** |

### Como o `auto` classifica (nesta ordem)

1. Tem parte de imagem → `vision`.
2. Tem parte de áudio (`input_audio`) → `audio`.
3. **Nunca escolhe `code`** (decisão de 2026-11-15): os chamadores do ForgeRouter são agentes e serviços que conversam e chamam ferramentas, não editam código. `forgerouter/code` é explícito e atendido só por modelos gerais com `code` + `tool_call` (nunca por modelos só de código).
4. Dica de raciocínio por palavra inteira ("passo a passo", "prove", "chain of thought", "pense com cuidado", "análise profunda" etc.) → `reasoning`.
5. Senão, por tamanho do pedido: **simple** (< ~1.500 caracteres) · **standard** (< ~8.000) · **complex** — onde o **histórico conta só 1/4 do peso** (um "obrigado" numa conversa longa não vira complex); com tools presentes, o piso é `standard`.

Antes da classificação, o roteador remove blocos de contexto injetados (memória do agente, listas de tarefas preservadas, compactação anterior) para não classificar errado.

### Cadeias por demanda (tela Tasks)

- Cada classe de demanda tem um card com sua cadeia de modelos. **Edit** destrava a manutenção (reordenar, remover, buscar modelo); **Save** persiste; **Reset** volta para a cadeia automática (rascunho — só persiste com Save).
- **Cadeia vazia = automática por banda de rank:** simple < 30 · standard 30–49 · complex ≥ 50 · reasoning/vision/audio/code = só modelos com a capability no catálogo. Dentro da cadeia, a ordem usa o score dinâmico.
- A classe resolvida é gravada por route event (`route_events.demand`, NULL para pedidos de modelo concreto) para auditoria.
- O painel **Auxiliary tasks** mapeia as tarefas do Hermes (Main model, Vision, Compression, TTS…) para grupos `forgerouter/*` e fornece Base URL + token do agente aux-tasks para colar na configuração do Hermes.

### Task map (mapa de tarefas do agente)

Na tela My Agents, cada cartão de agente mostra o seu task map — quais tarefas vão para qual grupo de demanda:

| Tarefa | Grupo (padrão observado) |
|---|---|
| Main model | `forgerouter/auto` |
| Vision | `forgerouter/vision` |
| Web Extract, Compression, Skills Hub, Approval, Title Gen, Profile Describer | `forgerouter/simple` |
| MCP, Triage Specifier, Curator | `forgerouter/standard` |
| Kanban Decomposer | `forgerouter/complex` |
| TTS Audio Tags | `forgerouter/audio` |

Os grupos de tarefas do agente (simple, standard, complex, reasoning, vision, audio, code) são clicáveis no cartão: clicar liga/desliga o grupo inteiro para aquele agente.

### Janela de contexto e roteamento seguro

- **Piso mínimo virtual:** para rotas virtuais (`forgerouter/*`), só entram candidatos com janela de contexto conhecida de pelo menos **64k tokens** (`MINIMUM_VIRTUAL_CONTEXT`). Janela desconhecida/não catalogada também é excluída — um pedido concreto de modelo pode usar modelo abaixo de 64k ou sem catálogo quando o prompt cabe nele; só as rotas virtuais carregam o piso.
- **Roteamento seguro por contexto:** o roteador nunca chama conscientemente um candidato cuja janela útil real (em `trigger_percent`%, padrão 80) seja menor que o prompt normalizado. Candidatos com janela conhecida vêm primeiro; depois os de janela desconhecida.
- **`GET /v1/models` anuncia a janela garantida de cada modelo virtual** como a menor janela conhecida de todo o seu pool de fallback alcançável (não só do início da cadeia), com escopo da chave do agente quando apresentada. É apenas informativa (orçamento do lado do cliente); a garantia real por requisição vem da partição de candidatos.
- **Descoberta ativa de contexto:** `app/validation/context_probe.py` testa o modelo ao vivo com prompts preenchidos para confirmar a janela real (a partir de 64k, refinando para cima ou para baixo). Custa até 5 chamadas reais por modelo candidato — é opt-in (`POST /admin/pricing/discover-context`, `scripts/discover_context_windows.py`) e **nunca** é ligado ao health scan nem ao caminho de requisição. Resultados vão para `config/model_context_discovered.json`, chaveados canonicamente (um probe beneficia todos os aliases daquele modelo).

### Compactação e truncamento de contexto

| Recurso | Tipo | Padrão | Descrição |
|---|---|---|---|
| Compactação de contexto | Sem perda | **Ligada** | Antes de montar o payload, normaliza o whitespace das mensagens (espaços no fim, linhas em branco, JSON de `tool` minificado). Nenhum conteúdo semântico é removido. Contagens de tokens antes/depois são registradas por requisição (`prompt_tokens_raw`, `prompt_tokens_compacted`) e agregadas no uso. Partes multimodais (imagem/áudio) nunca são tokenizadas como texto: o payload é substituído por um placeholder com estimativa fixa por item (imagem 1500, áudio 300 tokens). |
| Truncamento de contexto | Com perda | **Desligada** | Válvula de segurança para históricos que crescem sem controle: quando os tokens estimados passam de uma porcentagem configurável da janela real do modelo selecionado, as voltas mais antigas são **resumidas por um modelo barato** (preservando nomes, decisões, números) e substituídas por uma nota condensada; se o resumo falhar, cai para um corte mecânico simples. Se nem o conteúdo protegido (mensagens de sistema + última volta) couber em nenhum candidato, a requisição é rejeitada com `413 context_too_large` antes de qualquer provedor ser chamado. |

Configuração em `GET`/`POST /admin/settings/context-compaction` e `/admin/settings/context-truncation`.

---

## 7. Agentes

### O que é um agente

Um agente é um cliente conectado ao ForgeRouter — um agente de IA (Athos, Maia, Lara…) ou um consumidor interno de serviço (ex.: Hindsight). Cada agente tem **sua própria chave de API**, usada como Bearer token nas requisições, e **seus próprios controles de modelo**: quais modelos ele pode usar, em quais grupos de demanda, com qual orçamento mensal de referência.

### Agentes na instância em produção (observado em 11/12/2026)

16 agentes cadastrados:

| Agente | Função | Tipo |
|---|---|---|
| Athos | Chief of Staff | agent |
| Aegis | Security | agent |
| Themis | Compliance & Legal Officer | agent |
| Scriba | Documentation | agent |
| Mnemosyne | Context and handoff | agent |
| Hephaestus | DevOp and Operations | agent |
| Daedalus | Engineering | agent |
| Atlas | Planning and Taskflow | agent |
| Aramis | Agente Codex CLI | agent |
| Porthus | Agente Claude CLI | agent |
| Hindsight | Serviço — backend compartilhado de LLM/embedding | service |
| Kairos | Growth & Market Timing | agent |
| Lara | Agente de negócio do site Darckware | agent |
| Dartan | — | agent |
| Maia | Assistente pessoal — WhatsApp | agent |
| CoreTI | Vision OCR de DANFE | agent |

Cada cartão de agente na tela My Agents mostra: tipo (`agent`/`service`), função, **Tokens** e **Messages** (uso acumulado), **Providers** e **Models healthy** (ex.: 6 provedores, 43/47 healthy), um sparkline de uso, os grupos de tarefas com contagens, o task map, as capabilities (`text`, `code`, `reasoning`, `tool_call`, `vision`, `embedding`, `audio`), a classificação de custo (`free`/`paid`/`local`) e os botões **Edit Agent** e **Delete**.

### Controles por agente (tela Edit Agent)

- **Identidade:** nome, descrição, tipo (Conversational/Service).
- **Chave de API:** com botão Generate (a chave atual segue válida até a nova ser gerada; a nova é exibida uma única vez). Rotação (`rotate-key`) mantém a identidade e os controles de modelo; **Duplicate** clona os controles para um novo agente com chave nova.
- **Monthly budget (USD):** orçamento mensal de referência (`0` = sem teto). É apenas referência — a aplicação é feita pelo agente, não pelo ForgeRouter.
- **Runtime config path:** caminho de configuração usado pela rotação de chave.
- **Connect a coding tool:** snippets prontos (Claude Code, Codex CLI, Hermes Agent, Antigravity CLI) com base URL `http://localhost:2100/v1`, modelo `forgerouter/auto` e a chave do agente, além de comandos de teste.
- **Model controls:** busca ("Search model to add…"), botão "Add all healthy", modelos associados como pills (nome, tier, contexto, preço por 1M de tokens, badges de capability). Modelos novos aparecem aqui depois de um scan. Marcar associa ao agente; desmarcar remove. Modelos que falham no health check são desmarcados automaticamente.
- **Ações:** Rotate API key, Duplicate, Delete agent; **Save & Return (N models)** / Cancel.

### Regras de operação dos agentes

- **A chave do agente atribui o consumo a ele** (`route_events.agent_id`) e, quando o agente tem linhas em `ai_router.agent_models`, **restringe o roteamento àqueles modelos**.
- Falhas de lookup de agente **nunca quebram o roteamento**.
- A proteção dos endpoints `/v1/*` e de escrita em `/admin/*` ativa automaticamente quando existe ao menos um agente habilitado; sem agentes (ou sem banco), a área admin fica aberta para a configuração inicial.
- **Nunca adicionar modelos de roteamento** (`forgerouter/*` como modelo de provedor, `openrouter/auto`, `openrouter/free` etc. — ver seção 4).
- **Mudanças em agentes seguem a regra de homologação:** listar primeiro, homologar, depois executar — e considerar **todos os agentes**, não só um.

### Estado de operação observado (11/12/2026, para contexto)

- Athos e Aegis receberam 2 modelos gratuitos homologados do OpenRouter (`openrouter/google/gemma-4-31b-it:free` e `openrouter/google/gemma-4-26b-a4b-it:free`), passando a 44 modelos cada. A associação dos mesmos 2 modelos aos outros 14 agentes estava pendente de homologação.
- `groq/allam-2-7b` foi associado ao Athos (45 modelos), mas o contador de provedores do cartão continuou em 6 — o registro formal de provedor acontece na página Routing (ver pendência na seção 12).
- A chave do opencode zen estava expirada (7 modelos gratuitos indisponíveis até a renovação) — renovação em andamento com e-mail provisório.

---

## 8. API

### Base e autenticação

- **Base URL (standalone):** `http://127.0.0.1:2100`. **Produção:** `https://forgerouter.darckware.net`.
- **Autenticação nos endpoints `/v1/*` e de escrita em `/admin/*`:** `Authorization: Bearer <agent-key>` (chave emitida por agente em `ai_router.agents`) ou sessão do painel. **Não existe chave mestra no ambiente.**
- A proteção só ativa automaticamente quando existe ao menos um agente habilitado; sem agentes (ou sem banco), a área admin fica aberta para a configuração inicial.
- A resposta traz os headers `x-proxyrouter-request-id` e `x-proxyrouter-model` (qual modelo serviu de fato).

### Endpoints de roteamento (compatíveis com clientes)

| Endpoint | Uso |
|---|---|
| `POST /v1/chat/completions` | OpenAI-compatible; suporta `stream: true` e tools |
| `GET /v1/models` | Modelos reais + virtuais (`forgerouter/*`) |
| `POST /v1/messages` | Anthropic Messages API (para clientes como Claude Code) |
| `POST /v1/responses` | OpenAI Responses API (para o Codex CLI — obrigatório desde que o Codex removeu o suporte a Chat Completions na v0.138) |
| `POST /v1/embeddings` | OpenAI-compatible; passa pela mesma seleção por saúde e fallback do chat |

Os três protocolos de chat são traduzidos para a mesma requisição interna e compartilham seleção de candidatos, fallback e lógica de saúde. O streaming é **real e incremental**: os tradutores consomem o stream OpenAI chunk a chunk e reemitem o evento do protocolo de destino à medida que chega — não é uma resposta completa retransmitida depois como um burst SSE sintético.

### Exemplos

Chat com roteamento automático:

```bash
curl http://127.0.0.1:2100/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <agent-key>" \
  -d '{
    "model": "forgerouter/auto",
    "messages": [{"role": "user", "content": "Hello!"}]
  }'
```

Pedido de uma classe de demanda específica:

```bash
curl http://127.0.0.1:2100/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <agent-key>" \
  -d '{"model": "forgerouter/code", "messages": [{"role": "user", "content": "Write a bubble sort in Rust"}]}'
```

Listar os modelos disponíveis:

```bash
curl http://127.0.0.1:2100/v1/models
```

Embedding:

```bash
curl http://127.0.0.1:2100/v1/embeddings \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <agent-key>" \
  -d '{"model": "auto", "input": "Hello, world!"}'
```

Qualquer SDK compatível com OpenAI funciona apontando o `base_url` para `http://127.0.0.1:2100/v1`. Claude Code e o Codex CLI podem apontar diretamente para `http://127.0.0.1:2100` (`/v1/messages` e `/v1/responses`, respectivamente), usando a chave de API de um agente como bearer token.

### Saúde e observabilidade

| Endpoint | Uso |
|---|---|
| `GET /health` | Status, versão e `git_sha` da imagem em execução |
| `GET /admin/providers/health` | Histórico de saúde por modelo |
| `GET /admin/providers/readiness` | Quais variáveis de chave estão configuradas (só nomes + booleano, nunca valores) |
| `GET /admin/providers/registry` | Registro de provedores/modelos |
| `GET /admin/routes/recent` | Tentativas de roteamento recentes |
| `GET /admin/usage` e `/admin/usage/yearly[-by-demand]` | Uso agregado por agente/ano/mês, incluindo tokens economizados pela compactação de contexto |

### Autenticação do painel

| Endpoint | Uso |
|---|---|
| `POST /auth/login` | Login do painel (protegido por reCAPTCHA v2 quando configurado) |
| `POST /auth/sso` | SSO confiável de aplicação parceira |
| `GET /auth/me` | Sessão atual |
| `POST /auth/change-password` | Troca de senha |
| `POST /auth/logout` | Logout |

### Administração (resumo)

- **Leitura pública** (nunca expõe valores de segredos; chaves de agente/provedor são mascaradas): `/admin/providers/health`, `/admin/providers/readiness`, `/admin/providers/registry`, `/admin/routes/recent`, `/admin/agents`, `/admin/usage`. O painel depende de carregá-los sem token.
- **Escrita protegida** por chave de agente ou sessão do painel: gerenciamento de provedores (`/admin/providers/*`: registro, saúde, readiness, rescan, resync, discover-models, validate, CRUD), agentes (`/admin/agents/*`: criação, rotação/revelação de chave, duplicação, modelos permitidos, orçamento, deploy-config), rotas de demanda (`/admin/demand-routes/*`), configurações de contexto (`/admin/settings/context-compaction`, `/admin/settings/context-truncation`, `/admin/settings/response-cache`), preços (`/admin/pricing/*`: sync, discover-context) e uso (`/admin/usage/*`, `/admin/usage/archive`, `/admin/routes/recent`).
- **Revelação de chave** (`GET /admin/providers/{name}/key`, `GET /admin/agents/{name}/key`) é propositalmente restrita e **não** é exposta via MCP.
- A documentação interativa do FastAPI (`/docs`, `/redoc`, `/openapi.json`) é **desabilitada por padrão** e só é habilitada quando `APP_ENV` é `development`/`dev`/`homolog`/`homologacao`/`staging`. A superfície completa de endpoints está em `app/main.py`.
- **Rescan vs. resync:** `POST /admin/providers/rescan` é uma re-verificação de saúde que pula modelos desligados manualmente e religa os desligados automaticamente que voltarem a escanear saudáveis; `POST /admin/providers/resync` é uma re-descoberta/catalogação/scan completa de todos os provedores (também respeita `manual_off`).

### Servidor MCP (`/mcp`)

Servidor MCP (SDK oficial, montado em `/mcp`) com uma superfície majoritariamente de leitura sobre os mesmos dados de provedor/modelo/agente do painel — **10 ferramentas de leitura** (`list_providers`, `provider_health`, `provider_readiness`, `list_models`, `model_pricing`, `demand_routes`, `list_agents`, `recent_routes`, `usage_summary`, `settings_overview`) mais uma exceção deliberadamente destrutiva, `delete_agent`, com dupla confirmação (`confirm=True`). Cada ferramenta reutiliza a mesma função de consulta/mascaramento do endpoint REST equivalente. A autenticação é por ferramenta (header `authorization`, mesmo critério de `require_admin()`); a revelação de segredos não é exposta.

---

## 9. Operação do painel (passo a passo)

### Acesso

1. Abrir o painel (`https://forgerouter.darckware.net` em produção; `http://127.0.0.1:2100/` em standalone).
2. Na tela de login ("Bem-vindo de volta"), informar usuário e senha e resolver o reCAPTCHA "Não sou um robô" (quando configurado), e clicar em **Entrar**.
3. O menu da conta oferece: Conta, Alterar senha, Sobre, Tema (Light/Dark/System), Sync e Sair.

### Tela principal — My Agents (observada em produção)

A tela principal é **My Agents** — "View and manage all your connected AI agents. Each agent authenticates with its own API key."

**Ações globais:**

| Botão | O que faz |
|---|---|
| **Connect Agent** | Abre o formulário de novo agente: nome, descrição, tipo (Conversational/Service), chave de API gerada automaticamente (exibida uma única vez), Monthly budget opcional em USD (`0` = sem teto, apenas referência) e Runtime config path opcional (usado pela rotação). |
| **Run scan** | "Discover new models, re-catalog and health-scan every provider — unhealthy models are unchecked (on/off) and all agents are updated." Descobre modelos novos, re-cataloga e faz health-scan de todos os provedores; modelos não saudáveis são desmarcados e todos os agentes são atualizados. |
| **Refresh** | "Re-check health and latency of the registered models — unhealthy models are unchecked." Re-verifica saúde e latência dos modelos registrados. |
| **Associate healthy to all agents** | "Associate and enable all healthy and online models for all agents." Associa **todos** os modelos saudáveis a **todos** os agentes — não é uma seleção parcial. Usar somente com homologação explícita, pois pode exceder o escopo aprovado. |

**Por agente (cartão):** clicar num grupo de tarefas liga/desliga o grupo inteiro para aquele agente. **Edit Agent** abre a tela de edição (ver seção 7). **Delete** remove o agente.

### Páginas documentadas no repositório (MANUAL.md)

| Página | O que faz |
|---|---|
| Agents | Keys, controles de modelo por agente, uso |
| Overview | Métricas de 30 dias, grupos de modelos, compactação, custo por modelo |
| Messages | Log bruto de todas as rotas (com a classe `demand` gravada) |
| Routing | Providers/modelos, saúde, validate, cadastro |
| Tasks | Chains por demanda + tarefas auxiliares do Hermes |
| Playground | Chat de teste pelo router (conta como o agente escolhido) |
| Users / Access Profiles | Login do painel e permissões por módulo |

> **Discrepância observada (pendente de confirmação — seção 12):** na instância em produção em 11/12/2026, a navegação lateral estava **vazia** em todos os estados (expandida, recolhida, hover e após reload) — sem links para Routing/Providers/Models/Metrics/Settings — e as URLs diretas `/routing`, `/providers`, `/models`, `/metrics` e `/settings` retornaram `{"detail":"Not Found"}`. A única tela principal acessível era My Agents (`/`). O texto dos controles de modelo cita uma "Routing page" para registrar provedores formalmente — essa página não era alcançável por menu, link ou URL direta na data observada.

### Rotinas recomendadas (cron)

```bash
# Scan de saúde em lote (porcentagem do pool por execução, para cron)
docker run --rm --network foundation_network --add-host=host.docker.internal:host-gateway \
  --env-file .env -e PYTHONPATH=/app forgerouter:latest python3 scripts/health_scan_sync.py --percent 20

# Sync de preços de referência (catálogo + preços ao vivo + backfill histórico)
docker run --rm --network foundation_network --add-host=host.docker.internal:host-gateway \
  --env-file .env -e PYTHONPATH=/app forgerouter:latest python3 scripts/sync_pricing.py
```

Outros scripts: `keepalive_subscriptions.sh` (manter assinaturas OAuth ativas), `discover_context_windows.py` (descoberta de janelas de contexto), `save_auth_token.py`, `subscription_smoke.py`, `zai_oauth_check.py`, `xai_oauth_login.py`, `update_pricing.py`, `backfill_reference_cost.py`.

### Consultas úteis de auditoria (SQL)

```sql
-- Distribuição real por classe de demanda (últimos 7 dias)
SELECT demand, status, count(*) FROM ai_router.route_events
WHERE created_at > now() - interval '7 days' GROUP BY 1, 2 ORDER BY 1, 2;

-- Últimas rotas de uma classe
SELECT r.created_at, r.status, r.error_type, m.public_id
FROM ai_router.route_events r
LEFT JOIN ai_router.models m ON m.model_id = r.selected_model_id
WHERE r.demand = 'code' ORDER BY r.route_id DESC LIMIT 20;
```

---

## 10. Segurança e credenciais

### Princípios

- **Sem chave mestra:** endpoints de escrita exigem a chave de um agente registrado ou uma sessão válida do painel; a proteção ativa sozinha assim que um agente é habilitado.
- **Senhas com hash:** usuários do painel usam PBKDF2 (`ai_router.users`); sessões expiram após 7 dias.
- **Nenhum segredo é exposto pela API:** os endpoints de readiness/registro retornam apenas nomes de variáveis de ambiente e um booleano "configurado", nunca o valor da chave. Chaves de agente/provedor são mascaradas em leituras; a revelação de chave é um endpoint separado e restrito, não exposto via MCP.
- **Nenhuma conversa é persistida por design** — a única exceção é um preview de ~100 caracteres da última mensagem do usuário por requisição (`route_events.prompt_preview`), mantido para auditar no que um agente está gastando sua cota.
- **Falhas de banco nunca derrubam o roteamento** (ver seção 2).
- **Segredos reais (`.env`) nunca devem ser commitados**; usar `.env.example` como referência de formato.
- **Login protegido por Google reCAPTCHA v2** (desde 2026-09-08): `_verify_recaptcha` é chamado em `/auth/login` antes da autenticação, usando `RECAPTCHA_SECRET_KEY` (`.env`). Fail-open quando vazio. O par de chaves da produção tem escopo para `forgerouter.darckware.net` (separado do par do ForgeHub). O frontend só renderiza o widget quando `VITE_RECAPTCHA_SITE_KEY` está definida em `frontend/.env` **antes** do build — o Vite nunca lê o `.env` da raiz do repositório.
- **Documentação da API desabilitada por padrão** (ver seção 3): `/docs`, `/redoc` e `/openapi.json` só existem quando `APP_ENV` é de desenvolvimento/homologação.
- **Flags de segurança no `.env`:** `ENABLE_PAID_FALLBACK`, `REDACT_SECRETS=true`, `LOG_PROMPTS=false`.

### Gestão de credenciais na Darckware

- Chaves de provedor e chaves de agente são gerenciadas **dentro do painel** do ForgeRouter (cadastro de provedor, rotação de chave de agente). A chave nova gerada é exibida **uma única vez**.
- Senhas e logins da operação são guardados no **ForgeVault** (cofre central de credenciais da Darckware), nunca em chat, arquivos, logs ou código.
- **Regra de homologação para mudanças:** listar primeiro, homologar, depois executar. Nunca adicionar modelos de roteamento. Mudanças consideram todos os agentes, não só um.
- **Cuidado com capturas de tela:** a tela de edição de agente pode exibir a chave de API do agente — não capturar nem publicar telas com chaves, tokens, senhas ou credenciais.

### Testes

```bash
# Suíte completa
docker compose run --rm forgerouter pytest -q

# Um arquivo ou teste específico
docker compose run --rm forgerouter pytest tests/test_chat_fallback.py -q
docker compose run --rm forgerouter pytest tests/test_chat_fallback.py::test_chat_falls_back_to_next_candidate -q
```

A suíte (40 arquivos em `tests/`) usa o `TestClient` do FastAPI e faz monkeypatch das funções importadas em `app.main` — nenhum banco de dados ou provedor real é necessário para rodar. Uma fixture `autouse` em `tests/conftest.py` reseta o estado de roteamento em memória (circuit breaker, sticky routing) entre os testes.

### Deploy

Não há pipeline de CI/CD (GitHub Actions ou similar) neste repositório — build e deploy são manuais via `./scripts/build.sh` e `docker compose up -d`, com o commit atual gravado na imagem e exposto em `GET /health` para verificação contra `docker images` ou `git rev-parse HEAD`.

---

## 11. FAQ

**O que acontece se um provedor cair no meio de uma requisição?**
O ForgeRouter tenta o próximo candidato saudável da cadeia, em ordem. Só quando todos os candidatos falham a resposta é `502 all_providers_failed`. Se o provedor já começou a transmitir (streaming), o failover não é mais possível — o stream termina mais cedo.

**Pedir um modelo específico impede o fallback?**
Não. O modelo pedido é uma preferência — vai primeiro — e o restante do pool saudável continua como fallback automático. Um 429 no modelo pedido nunca para o chamador.

**O que é `forgerouter/auto`?**
O modelo virtual que classifica cada pedido sozinho (imagem → vision; áudio → audio; dica de raciocínio → reasoning; senão por tamanho: simple/standard/complex) e roteia pela cadeia da classe resolvida. É o recomendado para uso geral.

**Por que o `auto` nunca escolhe `code`?**
Decisão de 2026-11-15: os chamadores do ForgeRouter são agentes e serviços que conversam e chamam ferramentas, não editam código. `forgerouter/code` é explícito e atendido só por modelos gerais com `code` + `tool_call`.

**O que significa "43/47 healthy" no cartão do agente?**
43 dos 47 modelos associados àquele agente passaram no último health check. Lara e Maia exibiam 42/45 na data observada (13/12/2026) — a diferença é o conjunto de modelos associados a cada agente, não um problema.

**Um modelo saudável no scan falha na requisição real. Por quê?**
Possível diferença de payload entre a sonda e a requisição real. Ver `error_type` na página Messages e testar o modelo direto com o payload do roteador.

**Um modelo sumiu do roteamento e voltou em 10 minutos. É normal?**
Sim — é o cooldown de runtime (429/timeout). O `Retry-After` do provedor pode alongar o retorno.

**Um modelo não volta nunca. O que fazer?**
É falha dura (auth/404/veredito do scanner): usar Refresh/rescan e conferir a chave do provedor.

**Um modelo OFF não religa nem com Refresh. Por quê?**
Foi desligado manualmente (`manual_off`) — Refresh/Resync nunca o religam. É preciso religar à mão no editor do provedor.

**Por que tudo vai para o mesmo modelo?**
Sticky routing (10 minutos) — comportamento esperado, pois preserva o cache de prompt do provedor. `STICKY_TTL_SECONDS=0` desliga.

**O que é o custo exibido no painel?**
Custo de **referência** (oportunidade): o que a requisição custaria nas tarifas comerciais públicas de um modelo equivalente. O custo real é quase sempre zero, pois o roteamento é construído em torno de tiers gratuitos. Nunca confundir com cobrança.

**O ForgeRouter guarda minhas conversas?**
Não, por design. A única exceção é um preview de ~100 caracteres da última mensagem do usuário por requisição, para auditoria de uso de cota.

**Como uso o ForgeRouter com Claude Code ou Codex CLI?**
Aponte o cliente para o ForgeRouter (`/v1/messages` para Claude Code, `/v1/responses` para Codex CLI) usando a chave de API de um agente como bearer token. Na tela Edit Agent há snippets prontos em "Connect a coding tool" (Claude Code, Codex CLI, Hermes Agent, Antigravity CLI).

**O que é o `local` (Ollama)?**
Modelos rodando na própria máquina (`http://127.0.0.1:11434/v1`), sem chave. É o tier 4 — fallback de último recurso.

---

## 12. Pendências de confirmação

Itens que **não puderam ser confirmados** com as fontes consultadas. Não tratar como fato até verificação.

1. **Página Routing / cadastro formal de provedores na instância em produção.** Na observação de 11/12/2026, a navegação lateral do painel estava vazia e as URLs `/routing`, `/providers`, `/models`, `/metrics` e `/settings` retornaram `{"detail":"Not Found"}`. O MANUAL do repositório documenta as páginas Routing, Tasks, Overview, Messages, Playground e Users — confirmar se existem na instância em produção, se estão em outra rota, ou se o painel em produção é uma versão de página única (My Agents). Consequência prática: o registro formal de um provedor novo (ex.: groq) não pôde ser confirmado pelo contador de provedores.
2. **Registro formal do provedor groq.** `groq/allam-2-7b` foi associado ao Athos em 11/12/2026, mas o contador de provedores do cartão permaneceu em 6. Confirmar na página Routing (quando acessível) se o groq está registrado formalmente.
3. **Renovação da chave opencode zen.** A chave estava expirada em 11/12/2026 (7 modelos gratuitos indisponíveis). A renovação com e-mail provisório estava em andamento; o resultado não foi confirmado até 13/12/2026.
4. **Associação dos 2 modelos gemma aos 14 agentes restantes.** Athos e Aegis receberam os modelos em 11/12/2026 (44 modelos cada). Themis, Scriba, Mnemosyne, Hephaestus, Daedalus, Atlas, Aramis, Porthus, Hindsight, Kairos, Lara, Dartan, Maia e CoreTI aguardavam homologação para receber a mesma associação.
5. **Nomes substitutos dos 7 modelos OpenRouter homologados que não existiam mais no catálogo** (lista oferecida em 11/12/2026, sem resposta): aguardam homologação de Marcelo.
6. **As 10 sugestões de ajuste/correção do painel** entregues em 11/12/2026 (navegação lateral vazia, página Routing, saúde/latência por modelo, renovação opencode zen, revisão de provedores com saúde zero, alinhamento de nomes de modelos, uniformização de contadores, diferença Lara/Maia 40 vs 42 modelos, módulo de métricas, grupos com zero modelos de embedding/local): nenhuma homologada até 13/12/2026.
7. **Contagens atuais de provedores, modelos e saúde.** Os números citados nesta documentação são retratos de 11/12/2026 (scan: 7/29 provedores, 65/322 modelos) e 13/12/2026 (43/47 healthy na maioria dos agentes). O pool muda a cada scan — reconfirmar no painel antes de citar números.
8. **Planos de assinatura habilitados na instância em produção.** O repositório documenta Claude Code, Codex, Antigravity, Z.ai, DeepSeek, xAI Grok e Nous Portal; no scan de 11/12/2026, openai-codex tinha 8/8 saudáveis, enquanto claude-code (0/4) e google-antigravity (0/20) tinham zero — confirmar quais planos estão de fato configurados e logados na instância.
9. **Missão de apresentação do ForgeRouter.** Marcelo informou em 11/12/2026 que daria a missão de apresentar como usar o ForgeRouter; o detalhamento não foi feito até 13/12/2026.
10. **Documentação interativa (`/docs`) na instância em produção.** Desabilitada por padrão salvo `APP_ENV` de desenvolvimento/homologação — não verificado qual valor está em produção.
11. **Rotinas de cron em produção.** Os scripts de scan em lote e sync de preços existem no repositório; não foi confirmado se estão agendados na instância em produção.
12. **Compatibilidade do modelo `forgerouter/audio` com transcrição.** Os modelos Whisper do groq (`groq/whisper-large-v3`, `groq/whisper-large-v3-turbo`) existem no catálogo mas não foram associados (áudio de transcrição, não chat) — confirmar se o grupo audio do painel cobre transcrição ou apenas tarefas de áudio em texto (ex.: TTS Audio Tags).

---

## 13. Referências e fontes

- **Repositório:** `https://github.com/darckware/forgerouter` — commit `f4c3244`, `VERSION` 0.1.8, lido em 13/12/2026.
  - `README.md` (450 linhas) — visão geral, provedores, arquitetura, instalação, API, segurança.
  - `CLAUDE.md` — guia de arquitetura e convenções para agentes/desenvolvedores.
  - `INSTALL.md` — guia de instalação standalone, passo a passo manual e backup.
  - `DESIGN.md` (v3.2) — sistema de design e kit de marca.
  - `UX-CONTRACT.md` — contrato de UX, mapa de UI e fluxos.
  - `docs/MANUAL.md` — manual do operador (atualizado em 2026-07-11).
  - `docs/REGRAS_DA_APLICACAO.md`, `docs/SPEC.md`, `docs/DATABASE_DECISION.md`, `docs/HERMES_AI_PROXY_ROUTER_PRD_v2.md` — regras, especificação, decisão de banco e PRD.
  - `docs/SUBSCRIPTION_*_REFERENCE.md` — referências de autenticação por plano de assinatura.
  - `app/main.py`, `app/demand.py`, `app/ranking.py`, `app/routing_state.py`, `app/normalize.py`, `app/pricing.py`, `app/registry.py`, `app/storage.py`, `app/validation/*`, `app/providers/*`, `app/mcp_server.py` — código-fonte consultado.
  - `config/providers.yaml`, `config/model_catalog.json`, `config/model_pricing*.json` — registro e catálogos.
  - `db/001_initial.sql` a `db/054_context_action_check.sql` — migrações do schema `ai_router`.
- **Página pública:** `https://forgerouter.darckware.net` — lida em 13/12/2026 (headline, 3 features, rodapé).
- **Painel em produção:** `https://forgerouter.darckware.net` — acesso como "Lia Agente": mapeamento completo em 11/12/2026 (16 agentes, módulos, 10 sugestões, homologação de modelos) e capturas de tela em 13/12/2026 (`~/workspace/darckware/video3-capturas/`).
- **Kit de marca:** `assets/` do repositório; cópia local em `~/workspace/darckware/forgerouter-brand/`.
- **Vídeo 3 (ForgeRouter #1):** roteiro homologado em `~/workspace/darckware/roteiro-forgerouter-video3-introducao.md`; vídeo em `~/workspace/instagram/darckware-video-3-com-voz.mp4`.

---

*Documento gerado como rascunho para homologação. Nenhum conteúdo foi publicado ou enviado ao GitHub. Itens pendentes estão na seção 12.*
