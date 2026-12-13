# Conector MCP do ForgeRouter para Meta Muse

> **Status:** Ativo (`docs/MUSE_MCP_CONNECTOR.md`) — versão 1.0.0, 13/12/2026.\
> **Versão do documento:** 1.0.0 — 13/12/2026\
> **Escopo:** Integração do agente pessoal **Meta Muse** (e clientes MCP externos) ao **ForgeRouter** via Streamable HTTP (`/mcp`), conforme o padrão Darckware (`/root/project/web-app/docs/MCP_CONNECTOR_STANDARD.md`).\
> **Aprovado por:** Marcelo Darck (Darckware)

---

## Controle de versões

| Versão | Data | Autor | Descrição |
| --- | --- | --- | --- |
| 1.0.0 | 13/12/2026 | Dartan | Documentação operacional do conector MCP do ForgeRouter para Meta Muse, alinhada ao `MCP_CONNECTOR_STANDARD.md` v1.0.0. |

---

## 1. Visão geral e arquitetura

O **ForgeRouter** expõe seu servidor **Model Context Protocol (MCP)** via **Streamable HTTP** em `https://forgerouter.darckware.net/mcp` (aceitando `/mcp` e `/mcp/` diretamente, sem redirect `307`).

```mermaid
flowchart LR
    Muse["Meta Muse (Custom Connector)"] -->|"HTTPS POST /mcp<br/>Authorization: Bearer <agent_api_key>"| FR["ForgeRouter (FastAPI :2100)<br/>_NormalizeMcpPathMiddleware → /mcp/"]
    FR -->|"Bearer check (_require_agent / _require_admin)"| Tools["app/mcp_server.py (stateless HTTP)"]
    Tools -->|"Mascaramento de segredos"| DB["PostgreSQL / Registry"]
```

---

## 2. Provisionamento e conexão passo a passo

### 2.1. No ForgeRouter
1. Acesse o painel do ForgeRouter (`https://forgerouter.darckware.net`) → aba **Agents**.
2. Crie um agente dedicado (ex.: `muse`) e copie a **API Key** gerada.
3. **Nível de privilégio:**
   - **Padrão (somente leitura — recomendado para o Meta Muse):** qualquer API key de agente registrado tem acesso às tools de inspeção (`list_providers`, `list_models`, `list_agents`, `provider_health`, `provider_readiness`, `demand_routes`, etc.), sem poder alterar provedores nem excluir agentes.
   - **Administrativo (opcional):** apenas agentes listados em `FORGEROUTER_ADMIN_AGENTS` (padrão: `Athos`, `Hephaestus`) podem executar tools de escrita.
   - **Segurança:** chaves de API de provedores e de agentes **nunca** são reveladas em nenhuma tool MCP (sempre mascaradas).

### 2.2. No Meta Muse
1. Em **Settings → Connectors** (ou pelo chat do Meta Muse):
   > *"Create a custom connector named ForgeRouter for a remote streamable HTTP MCP server at `https://forgerouter.darckware.net/mcp` using Bearer token authentication."*
2. Informe os dados:
   - **Endpoint URL:** `https://forgerouter.darckware.net/mcp`
   - **Transport:** Streamable HTTP (MCP)
   - **Authentication:** Bearer Token / API Key → cole a API key do agente `muse` no prompt seguro.

---

## 3. Catálogo de tools MCP

### 3.1. Inspeção (qualquer agente autenticado)
- `list_providers` — provedores configurados com chaves mascaradas.
- `list_models` — catálogo de modelos, status de saúde e roteamento.
- `list_agents` — agentes registrados e associações de modelos.
- `demand_routes` — perfis de demanda e cadeias padrão de fallback.
- `provider_health` / `provider_readiness` — saúde e prontidão dos provedores.
- `recent_routes` / `usage_summary` / `settings_overview` / `model_pricing` — histórico recente, resumo de uso, configurações e preços.

### 3.2. Administração (apenas `FORGEROUTER_ADMIN_AGENTS` ou sessão admin)
- Gestão de provedores, descoberta/validação de modelos, rescan de saúde, sincronização de preços e `delete_agent` (com confirmação dupla `confirm=True`).

---

## 4. Segurança, rotação e validação

- **Revogação / rotação:** rotacione ou exclua o agente `muse` na aba **Agents** do ForgeRouter para invalidar imediatamente a chave antiga.
- **Teste rápido de conectividade (`initialize` sem 307):**
```bash
curl -s -i -X POST https://forgerouter.darckware.net/mcp \
  -H "Authorization: Bearer <AGENT_API_KEY>" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"verify","version":"1.0"}}}'
```
Resposta esperada: `HTTP/1.1 200 OK` com `serverInfo.name = "forgerouter"` (sem `307 Temporary Redirect`).
