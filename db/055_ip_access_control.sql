-- Access security module: IP/CIDR allowlist & blocklist per scope (llm, mcp, admin),
-- blocked access audit events, and enriched session monitoring metadata.

CREATE TABLE IF NOT EXISTS ai_router.ip_access_policies (
    scope TEXT PRIMARY KEY CHECK (scope IN ('llm', 'mcp', 'admin')),
    mode TEXT NOT NULL CHECK (mode IN ('allowlist_only', 'blocklist_only')),
    allow_internal_networks BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO ai_router.ip_access_policies (scope, mode, allow_internal_networks)
VALUES
    ('llm', 'allowlist_only', TRUE),
    ('mcp', 'allowlist_only', TRUE),
    ('admin', 'blocklist_only', TRUE)
ON CONFLICT (scope) DO NOTHING;

CREATE TABLE IF NOT EXISTS ai_router.ip_access_rules (
    rule_id BIGSERIAL PRIMARY KEY,
    cidr TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('allow', 'deny')),
    scope TEXT NOT NULL CHECK (scope IN ('llm', 'mcp', 'admin', 'all')),
    description TEXT NOT NULL DEFAULT '',
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_by TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (cidr, action, scope)
);

CREATE TABLE IF NOT EXISTS ai_router.ip_access_events (
    event_id BIGSERIAL PRIMARY KEY,
    client_ip TEXT NOT NULL,
    peer_ip TEXT NOT NULL,
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    scope TEXT NOT NULL,
    reason TEXT NOT NULL,
    user_agent TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ip_access_events_created_at
    ON ai_router.ip_access_events (created_at DESC);

-- Session monitoring enrichment (token stays private on the server; session_id is the public handle).
ALTER TABLE ai_router.sessions ADD COLUMN IF NOT EXISTS session_id BIGSERIAL;
ALTER TABLE ai_router.sessions ADD COLUMN IF NOT EXISTS ip_address TEXT;
ALTER TABLE ai_router.sessions ADD COLUMN IF NOT EXISTS last_ip TEXT;
ALTER TABLE ai_router.sessions ADD COLUMN IF NOT EXISTS user_agent TEXT;
ALTER TABLE ai_router.sessions ADD COLUMN IF NOT EXISTS last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now();

CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_session_id
    ON ai_router.sessions (session_id);

GRANT SELECT, INSERT, UPDATE, DELETE ON
    ai_router.ip_access_policies,
    ai_router.ip_access_rules,
    ai_router.ip_access_events
TO proxyrouter_user;

GRANT USAGE, SELECT ON SEQUENCE
    ai_router.ip_access_rules_rule_id_seq,
    ai_router.ip_access_events_event_id_seq,
    ai_router.sessions_session_id_seq
TO proxyrouter_user;
