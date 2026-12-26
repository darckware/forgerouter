-- 056_forgeauth_sso.sql
-- Vincula usuários humanos do ForgeRouter a identidades canônicas do ForgeAuth (OIDC SSO).
-- Regras: vínculo explícito por UUID (sem JIT provisioning), contas de agente (ex.: lia-agente)
-- permanecem fora do SSO humano.

ALTER TABLE ai_router.users
    ADD COLUMN IF NOT EXISTS forgeauth_identity_id UUID;

CREATE UNIQUE INDEX IF NOT EXISTS uq_users_forgeauth_identity_id
    ON ai_router.users (forgeauth_identity_id)
    WHERE forgeauth_identity_id IS NOT NULL;
