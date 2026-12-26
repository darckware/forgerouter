# Changelog — ForgeRouter

Todas as alterações notáveis do **ForgeRouter** são documentadas neste arquivo.
O projeto segue **Versionamento Semântico ([SemVer](https://semver.org/lang/pt-BR/))** no formato `MAJOR.MINOR.PATCH`, tendo o arquivo `VERSION` na raiz do repositório como fonte única de verdade.

## [0.3.0] - 2026-12-26

### Adicionado
- Integração SSO via ForgeAuth (OIDC Authorization Code + PKCE S256 + validação RS256 JWKS) com migração db/056_forgeauth_sso.sql, botão principal 'Entrar com ForgeAuth' e acesso local de emergência preservado (lia-agente fora do SSO humano).
- Carregamento dinâmico da chave pública reCAPTCHA via GET /auth/forgeauth/config e verificação fail-fast no scripts/build.sh para impedir builds sem reCAPTCHA em worktrees. Regras atualizadas em docs/REGRAS_DA_APLICACAO.md.

## [0.2.1] - 2026-12-25

### Segurança
- Atualização de dependências para zerar todos os 8 alertas do GitHub Dependabot: vite >=8.1.7 (6 CVEs), source-map-js >=1.2.2 (1 High) e pytest==9.0.3 (1 Medium).

## [0.2.0] - 2026-12-25

### Segurança
- Novo módulo **Segurança** no painel administrativo (`Administration → Segurança`) com 3 abas: Controle de IP, Monitoramento de Sessões e Auditoria de Bloqueios.
- Proteção fail-closed por IP/CIDR por escopo (`llm` `/v1/*`, `mcp` `/mcp*` e `admin` `/admin/*` + `/auth/*`), bloqueando chamadas externas à API de LLMs e MCP por padrão (`allowlist_only`) enquanto mantém acesso local (`127.0.0.1/32`, `::1/128` e redes privadas internas).
- Extração de IP real anti-spoofing (suporte a `CF-Connecting-IP` e travessia right-to-left de `X-Forwarded-For` apenas via proxies confiáveis, com falha fechada em cabeçalhos malformados).
- Proteção anti-auto-bloqueio em tempo real no PostgreSQL para regras do escopo `admin` e proteção obrigatória de loopback (`127.0.0.1/32`, `::1/128`).
- Monitoramento de sessões ativas com rastreamento de IP de origem, último IP, User-Agent e revogação individual ou em massa ("Encerrar outras sessões"), sem exposição de tokens.
- Rate limiting de login com proteção contra força bruta por `(IP, usuário)` e password spraying agregado por `IP`.
- Nova migration `db/055_ip_access_control.sql` criando as tabelas `ip_access_policies`, `ip_access_rules`, `ip_access_events` e enriquecendo `sessions`.

### Adicionado
- Sistema completo de **Controle de Versões** com `CHANGELOG.md` canônico, script automatizado `scripts/bump_version.py` para sincronizar `VERSION`, `pyproject.toml`, `frontend/package.json` e histórico de releases.
- Nova página administrativa **Versão** (`Administration → Versão`) exibindo paridade Backend vs Frontend, commit Git, data de build, versão do PostgreSQL, migrations empacotadas, checagem ativa de atualização do bundle e histórico completo de releases.
- Badge permanente da versão (`v0.2.0`) no rodapé da barra lateral do painel.

### Alterado
- `FastAPI(version=...)` agora lê dinamicamente o arquivo `VERSION` em vez de manter versão fixa em código.
- Endpoint `GET /admin/system/version` enriquecido de forma retrocompatível com `release_date`, `migrations_bundled_count`, `environment`, `python_version`, `components` e `changelog`.

## [0.1.8] - 2026-08-29

### Adicionado
- Cadastro dos provedores gratuitos OVHcloud, Novita AI e Pollinations no catálogo de provedores.
- Suporte a segredos do ForgeVault por UUID em `add_provider` via MCP e cabeçalho `User-Agent` compatível com Cloudflare.
- Suporte a `POST /mcp` sem redirecionamento `307` e liberação do host público `forgerouter.darckware.net` nas configurações de transporte MCP.
- Banner padrão Darckware de detecção automática de nova versão em produção (`NewVersionBanner`) e exibição da versão na tela de login.
- Modais validados de confirmação para exclusões críticas em Users, Access Profiles, Providers e Agents.
- Identidade visual Brand v3.2 (favicon, backdrop animado de roteamento e tokens atualizados).

## [0.1.7] - 2026-08-29

### Corrigido
- Importação do ícone `ExternalLink` no frontend do painel de roteamento.

## [0.1.6] - 2026-08-29

### Adicionado
- Links diretos para site oficial e portal de geração de chaves de API em todos os provedores cadastrados.

## [0.1.5] - 2026-08-29

### Adicionado
- Presets de provedores gratuitos e persistência do registro completo no PostgreSQL.

## [0.1.4] - 2026-08-29

### Alterado
- Descoberta de modelos passou a excluir meta-routers e modelos `auto` em todos os provedores.

## [0.1.3] - 2026-08-29

### Corrigido
- Exibição do placeholder `<KEY AGENT>` nos snippets de conexão de ferramentas de código.

## [0.1.2] - 2026-08-28

### Adicionado
- Tela "Sobre" inicial e endpoint `GET /admin/system/version` para detectar drift entre imagem Docker e código.
- Servidor MCP read-only e desativação de docs públicos do FastAPI em produção.

## [0.1.1] - 2026-08-27

### Adicionado
- Versionamento de imagem Docker em `scripts/build.sh` com `GIT_SHA` e `BUILD_DATE`, além de rotação de health-scan.

## [0.1.0] - 2026-08-25

### Adicionado
- Release inicial do ForgeRouter com proxy compatível OpenAI/Anthropic (`/v1/chat/completions`), pooling de provedores gratuitos por tier, failover automático e painel administrativo.
