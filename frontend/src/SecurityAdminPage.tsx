import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  Globe,
  Loader2,
  Lock,
  LogOut,
  Monitor,
  Plus,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
  Wifi,
} from 'lucide-react';

type IpScope = 'llm' | 'mcp' | 'admin';
type RuleScope = IpScope | 'all';
type IpMode = 'allowlist_only' | 'blocklist_only';
type RuleAction = 'allow' | 'deny';

type ScopePolicy = {
  scope: IpScope;
  mode: IpMode;
  allow_internal_networks: boolean;
  updated_at?: string | null;
};

type IpRule = {
  rule_id: number;
  cidr: string;
  action: RuleAction;
  scope: RuleScope;
  description: string;
  enabled: boolean;
  created_by: string | null;
  created_at: string | null;
};

type IpPolicyPayload = {
  current_ip: string;
  peer_ip: string;
  disabled_by_env: boolean;
  internal_networks: string[];
  policies: Record<IpScope, ScopePolicy>;
  rules: IpRule[];
  stats: {
    blocked_24h: number;
    total_rules: number;
    enabled_rules: number;
  };
};

type IpEvent = {
  event_id: number;
  client_ip: string;
  peer_ip: string;
  method: string;
  path: string;
  scope: string;
  reason: string;
  user_agent: string;
  created_at: string | null;
};

type ActiveSession = {
  session_id: number;
  user_id: number;
  username: string;
  full_name: string;
  is_admin: boolean;
  profile_name: string;
  ip_address: string;
  last_ip: string;
  ip_changed: boolean;
  user_agent: string;
  created_at: string | null;
  last_seen_at: string | null;
  expires_at: string | null;
  is_current: boolean;
};

type SessionsPayload = {
  sessions: ActiveSession[];
  stats: {
    active_sessions: number;
    unique_users: number;
    ip_changed_alerts: number;
  };
};

type TestResult = {
  allowed: boolean;
  scope: IpScope;
  ip: string;
  reason: string;
  matched_rule_id: number | null;
};

type FetchJson = <T,>(url: string, init?: RequestInit) => Promise<T>;
type ConfirmFn = (
  title: string,
  message: string,
  confirmLabel?: string,
  danger?: boolean,
) => Promise<boolean>;

const SCOPE_META: Record<IpScope, { label: string; routes: string; hint: string }> = {
  llm: {
    label: 'LLMs (/v1/*)',
    routes: '/v1/chat/completions, /v1/models, /v1/embeddings',
    hint: 'Recomendado: Somente Allowlist + redes internas do servidor para impedir vazamento externo de LLMs.',
  },
  mcp: {
    label: 'MCP (/mcp)',
    routes: '/mcp e /mcp/*',
    hint: 'Recomendado: Somente Allowlist + redes internas. Libere explicitamente se houver cliente MCP remoto.',
  },
  admin: {
    label: 'Admin & Login',
    routes: '/admin/* e /auth/*',
    hint: 'Permite bloqueio explícito ou travamento por Allowlist (com trava automática anti-auto-bloqueio).',
  },
};

function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    return d.toLocaleString('pt-BR', {
      day: '2-digit',
      month: '2-digit',
      year: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

function summarizeUa(ua: string): string {
  if (!ua) return 'Dispositivo não identificado';
  const low = ua.toLowerCase();
  const browser = low.includes('edg/')
    ? 'Edge'
    : low.includes('chrome/')
      ? 'Chrome'
      : low.includes('firefox/')
        ? 'Firefox'
        : low.includes('safari/') && !low.includes('chrome/')
          ? 'Safari'
          : low.includes('curl/')
            ? 'cURL'
            : low.includes('python') || low.includes('httpx')
              ? 'Python/HTTP'
              : 'Cliente HTTP';
  const os = low.includes('windows')
    ? 'Windows'
    : low.includes('mac os') || low.includes('macintosh')
      ? 'macOS'
      : low.includes('android')
        ? 'Android'
        : low.includes('iphone') || low.includes('ipad')
          ? 'iOS'
          : low.includes('linux')
            ? 'Linux'
            : '';
  return os ? `${browser} · ${os}` : browser;
}

export function SecurityAdminPage({
  fetchJson,
  onConfirm,
}: {
  fetchJson: FetchJson;
  onConfirm: ConfirmFn;
}) {
  const [tab, setTab] = useState<'ip' | 'sessions' | 'audit'>('ip');
  const [policyData, setPolicyData] = useState<IpPolicyPayload | null>(null);
  const [sessionsData, setSessionsData] = useState<SessionsPayload | null>(null);
  const [events, setEvents] = useState<IpEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // New rule form state
  const [cidr, setCidr] = useState('');
  const [action, setAction] = useState<RuleAction>('allow');
  const [scope, setScope] = useState<RuleScope>('llm');
  const [description, setDescription] = useState('');

  // Simulator state
  const [testIp, setTestIp] = useState('');
  const [testScope, setTestScope] = useState<IpScope>('llm');
  const [testResult, setTestResult] = useState<TestResult | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pol, sess, ev] = await Promise.all([
        fetchJson<IpPolicyPayload>('/admin/security/ip-policy'),
        fetchJson<SessionsPayload>('/admin/security/sessions'),
        fetchJson<{ events: IpEvent[] }>('/admin/security/ip-events?limit=100'),
      ]);
      setPolicyData(pol);
      setSessionsData(sess);
      setEvents(ev.events ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao carregar dados de segurança.');
    } finally {
      setLoading(false);
    }
  }, [fetchJson]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function updateScopePolicy(s: IpScope, mode: IpMode, allowInternal: boolean) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fetchJson('/admin/security/ip-policy/scope', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ scope: s, mode, allow_internal_networks: allowInternal }),
      });
      setNotice(`Política do escopo "${SCOPE_META[s].label}" atualizada.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Não foi possível atualizar a política.');
    } finally {
      setBusy(false);
    }
  }

  async function addRule(custom?: { cidr: string; action: RuleAction; scope: RuleScope; description: string }) {
    const target = custom ?? { cidr: cidr.trim(), action, scope, description: description.trim() };
    if (!target.cidr) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fetchJson('/admin/security/ip-rules', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(target),
      });
      if (!custom) {
        setCidr('');
        setDescription('');
      }
      setNotice(`Regra ${target.action.toUpperCase()} para ${target.cidr} cadastrada.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao adicionar regra de IP.');
    } finally {
      setBusy(false);
    }
  }

  async function toggleRule(rule: IpRule) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fetchJson(`/admin/security/ip-rules/${rule.rule_id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: !rule.enabled }),
      });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao alterar regra.');
    } finally {
      setBusy(false);
    }
  }

  async function deleteRule(rule: IpRule) {
    const ok = await onConfirm(
      'Remover regra de IP',
      `Remover a regra ${rule.action.toUpperCase()} ${rule.cidr} (${rule.scope})?`,
      'Remover',
      true,
    );
    if (!ok) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fetchJson(`/admin/security/ip-rules/${rule.rule_id}`, { method: 'DELETE' });
      setNotice(`Regra ${rule.cidr} removida.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao remover regra.');
    } finally {
      setBusy(false);
    }
  }

  async function runSimulator(e: React.FormEvent) {
    e.preventDefault();
    if (!testIp.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await fetchJson<TestResult>('/admin/security/ip-test', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ip: testIp.trim(), scope: testScope }),
      });
      setTestResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao simular IP.');
    } finally {
      setBusy(false);
    }
  }

  async function revokeSession(sess: ActiveSession) {
    const ok = await onConfirm(
      'Encerrar sessão ativa',
      sess.is_current
        ? 'Esta é a sua sessão atual. Ao encerrá-la você precisará fazer login novamente. Continuar?'
        : `Encerrar imediatamente a sessão de "${sess.username}" (${sess.last_ip || 'IP desconhecido'})?`,
      'Encerrar sessão',
      true,
    );
    if (!ok) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await fetchJson(`/admin/security/sessions/${sess.session_id}`, { method: 'DELETE' });
      setNotice(`Sessão #${sess.session_id} encerrada.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao encerrar sessão.');
    } finally {
      setBusy(false);
    }
  }

  async function revokeOtherSessions() {
    const ok = await onConfirm(
      'Encerrar todas as outras sessões',
      'Todas as sessões ativas no ForgeRouter serão desconectadas imediatamente, mantendo apenas a sua sessão atual.',
      'Encerrar outras sessões',
      true,
    );
    if (!ok) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await fetchJson<{ revoked: number }>('/admin/security/sessions/revoke-others', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({}),
      });
      setNotice(`${res.revoked} sessão(ões) encerrada(s).`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao encerrar sessões.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="securityPage">
      <div className="pageHeader">
        <div>
          <span className="eyebrow">Segurança & Controle de Acesso</span>
          <h1>Bloqueio por IP & Monitoramento de Sessões</h1>
          <p className="subtitle">
            Restrinja o acesso às LLMs (/v1/*) e ao MCP exclusivamente às aplicações do servidor, gerencie regras por IP/CIDR e monitore sessões ativas do painel.
          </p>
        </div>
        <div className="actions">
          <button type="button" className="button secondary" disabled={loading || busy} onClick={() => void loadAll()}>
            <RefreshCw size={15} className={loading ? 'spin' : ''} /> Atualizar
          </button>
        </div>
      </div>

      {policyData?.disabled_by_env && (
        <div className="alert">
          <strong>Atenção:</strong> o controle de IP está temporariamente desativado pela variável de ambiente <code>FORGEROUTER_IP_CONTROL_DISABLED</code>.
        </div>
      )}

      {error && <div className="alert">{error}</div>}
      {notice && (
        <div className="securityNotice">
          <CheckCircle2 size={16} /> <span>{notice}</span>
        </div>
      )}

      {/* KPI Summary Strip */}
      <div className="securityKpis">
        <div className="metric">
          <div className="metricIcon"><Globe size={18} /></div>
          <span>Seu IP atual detectado</span>
          <strong className="mono">{policyData?.current_ip ?? '—'}</strong>
        </div>
        <div className="metric">
          <div className="metricIcon"><Lock size={18} /></div>
          <span>Escopo LLMs (/v1/*)</span>
          <strong>
            {policyData?.policies.llm.mode === 'allowlist_only' ? 'Somente Servidor' : 'Aberto (Blocklist)'}
          </strong>
        </div>
        <div className="metric">
          <div className="metricIcon"><Ban size={18} /></div>
          <span>Bloqueios (24h)</span>
          <strong>{policyData?.stats.blocked_24h ?? 0}</strong>
        </div>
        <div className="metric">
          <div className="metricIcon"><Monitor size={18} /></div>
          <span>Sessões ativas</span>
          <strong>{sessionsData?.stats.active_sessions ?? 0}</strong>
        </div>
      </div>

      {/* Sub-navigation Tabs */}
      <div className="securityTabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'ip'}
          className={`securityTab ${tab === 'ip' ? 'active' : ''}`}
          onClick={() => setTab('ip')}
        >
          <ShieldCheck size={15} /> Controle de IP ({policyData?.stats.total_rules ?? 0})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'sessions'}
          className={`securityTab ${tab === 'sessions' ? 'active' : ''}`}
          onClick={() => setTab('sessions')}
        >
          <Monitor size={15} /> Monitoramento de Sessões ({sessionsData?.stats.active_sessions ?? 0})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'audit'}
          className={`securityTab ${tab === 'audit' ? 'active' : ''}`}
          onClick={() => setTab('audit')}
        >
          <ShieldAlert size={15} /> Auditoria de Bloqueios ({events.length})
        </button>
      </div>

      {/* TAB 1: IP ACCESS CONTROL */}
      {tab === 'ip' && (
        <>
          <section className="panel">
            <div className="panelHeader">
              <h2>Política por Escopo</h2>
              <span className="small">Precedência: Bloqueio (Deny) → Política do Escopo</span>
            </div>
            <div className="securityScopeGrid">
              {(['llm', 'mcp', 'admin'] as IpScope[]).map((s) => {
                const pol = policyData?.policies[s];
                const meta = SCOPE_META[s];
                const isStrict = pol?.mode === 'allowlist_only';
                return (
                  <div key={s} className="securityScopeCard">
                    <div className="securityScopeTop">
                      <div>
                        <strong>{meta.label}</strong>
                        <div className="mono small">{meta.routes}</div>
                      </div>
                      <span className={`status ${isStrict ? 'healthy' : 'unknown'}`}>
                        {isStrict ? 'Somente Allowlist' : 'Apenas Blocklist'}
                      </span>
                    </div>
                    <p className="small securityScopeHint">{meta.hint}</p>
                    <div className="securityScopeControls">
                      <label className="securityLabel">
                        Modo de acesso
                        <select
                          className="chip select big"
                          disabled={busy || !pol}
                          value={pol?.mode ?? 'allowlist_only'}
                          onChange={(e) =>
                            void updateScopePolicy(s, e.target.value as IpMode, pol?.allow_internal_networks ?? true)
                          }
                        >
                          <option value="allowlist_only">Somente Allowlist (bloqueia externos)</option>
                          <option value="blocklist_only">Apenas Blocklist (permite exceto bloqueados)</option>
                        </select>
                      </label>
                      <label className="check">
                        <input
                          type="checkbox"
                          disabled={busy || !pol || !isStrict}
                          checked={pol?.allow_internal_networks ?? true}
                          onChange={(e) =>
                            void updateScopePolicy(s, pol?.mode ?? 'allowlist_only', e.target.checked)
                          }
                        />
                        Permitir redes internas (127.0.0.1, Docker, Tailscale)
                      </label>
                    </div>
                  </div>
                );
              })}
            </div>
            {policyData && (
              <div className="panelNote small muted">
                <strong>Redes internas embutidas:</strong>{' '}
                <span className="mono">{policyData.internal_networks.join(' · ')}</span>
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panelHeader">
              <h2>Adicionar Regra de IP / CIDR</h2>
              {policyData?.current_ip && (
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => setCidr(policyData.current_ip)}
                >
                  <Wifi size={14} /> Usar meu IP atual ({policyData.current_ip})
                </button>
              )}
            </div>
            <div className="securityForm">
              <label className="securityLabel">
                IP ou CIDR (IPv4 / IPv6)
                <input
                  value={cidr}
                  onChange={(e) => setCidr(e.target.value)}
                  placeholder="Ex.: 95.111.252.124 ou 100.64.0.0/10"
                />
              </label>
              <label className="securityLabel">
                Ação
                <select className="chip select big" value={action} onChange={(e) => setAction(e.target.value as RuleAction)}>
                  <option value="allow">Permitir (Allow)</option>
                  <option value="deny">Bloquear (Deny)</option>
                </select>
              </label>
              <label className="securityLabel">
                Escopo
                <select className="chip select big" value={scope} onChange={(e) => setScope(e.target.value as RuleScope)}>
                  <option value="llm">LLMs (/v1/*)</option>
                  <option value="mcp">MCP (/mcp)</option>
                  <option value="admin">Admin & Login</option>
                  <option value="all">Todos os escopos</option>
                </select>
              </label>
              <label className="securityLabel">
                Descrição
                <input
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Ex.: Escritório, Servidor App X, IP abusivo"
                />
              </label>
              <div className="securityFormBtn">
                <button type="button" className="button" disabled={busy || !cidr.trim()} onClick={() => void addRule()}>
                  {busy ? <Loader2 size={15} className="spin" /> : <Plus size={15} />} Salvar regra
                </button>
              </div>
            </div>
          </section>

          <section className="panel">
            <div className="panelHeader">
              <h2>Regras Cadastradas</h2>
              <span className="small">{policyData?.rules.length ?? 0} regra(s)</span>
            </div>
            <div className="row head securityRuleRow">
              <span>CIDR / IP</span>
              <span>Ação</span>
              <span>Escopo</span>
              <span>Descrição</span>
              <span>Status</span>
              <span>Ações</span>
            </div>
            {(!policyData || policyData.rules.length === 0) ? (
              <p className="panelNote muted">
                Nenhuma regra personalizada cadastrada. Os escopos LLM e MCP seguem protegidos somente para redes internas do servidor.
              </p>
            ) : (
              policyData.rules.map((r) => (
                <div key={r.rule_id} className="row securityRuleRow">
                  <span className="mono">{r.cidr}</span>
                  <span>
                    <i className={`status ${r.action === 'allow' ? 'healthy' : 'unhealthy'}`}>
                      {r.action === 'allow' ? 'Permitir' : 'Bloquear'}
                    </i>
                  </span>
                  <span className="mono">{r.scope.toUpperCase()}</span>
                  <span className="small">{r.description || '—'}</span>
                  <span>
                    <button
                      type="button"
                      className={`status ${r.enabled ? 'healthy' : 'unknown'}`}
                      style={{ border: 0, cursor: 'pointer' }}
                      disabled={busy}
                      onClick={() => void toggleRule(r)}
                    >
                      {r.enabled ? 'Ativa' : 'Pausada'}
                    </button>
                  </span>
                  <span className="rowActions">
                    <button
                      type="button"
                      className="iconButton danger"
                      title="Remover regra"
                      disabled={busy}
                      onClick={() => void deleteRule(r)}
                    >
                      <Trash2 size={13} />
                    </button>
                  </span>
                </div>
              ))
            )}
          </section>

          <section className="panel">
            <div className="panelHeader">
              <h2>Simulador de Política ("Testar IP")</h2>
              <span className="small">Teste sem impacto antes de liberar ou bloquear</span>
            </div>
            <form className="securitySimForm" onSubmit={(e) => void runSimulator(e)}>
              <input
                value={testIp}
                onChange={(e) => setTestIp(e.target.value)}
                placeholder="Digite um IP para testar (ex.: 127.0.0.1 ou 203.0.113.50)"
              />
              <select
                className="chip select big"
                value={testScope}
                onChange={(e) => setTestScope(e.target.value as IpScope)}
              >
                <option value="llm">LLMs (/v1/*)</option>
                <option value="mcp">MCP (/mcp)</option>
                <option value="admin">Admin & Login</option>
              </select>
              <button type="submit" className="button secondary" disabled={busy || !testIp.trim()}>
                <Search size={14} /> Simular
              </button>
            </form>
            {testResult && (
              <div className="panelNote">
                <span className={`status ${testResult.allowed ? 'healthy' : 'unhealthy'}`}>
                  {testResult.allowed ? 'PERMITIDO' : 'BLOQUEADO (403)'}
                </span>{' '}
                <span className="mono">{testResult.ip}</span> no escopo{' '}
                <strong className="mono">{testResult.scope.toUpperCase()}</strong> — motivo:{' '}
                <code className="mono">{testResult.reason}</code>
              </div>
            )}
          </section>
        </>
      )}

      {/* TAB 2: ACTIVE SESSIONS MONITORING */}
      {tab === 'sessions' && (
        <section className="panel">
          <div className="panelHeader">
            <div>
              <h2>Sessões Ativas do Painel</h2>
              <span className="small">
                {sessionsData?.stats.active_sessions ?? 0} ativa(s) · {sessionsData?.stats.unique_users ?? 0} usuário(s)
                {(sessionsData?.stats.ip_changed_alerts ?? 0) > 0 &&
                  ` · ${sessionsData?.stats.ip_changed_alerts} alerta(s) de troca de IP`}
              </span>
            </div>
            <button
              type="button"
              className="button secondary"
              disabled={busy || (sessionsData?.sessions.length ?? 0) <= 1}
              onClick={() => void revokeOtherSessions()}
            >
              <LogOut size={14} /> Encerrar outras sessões
            </button>
          </div>
          <div className="row head securitySessionRow">
            <span>Usuário</span>
            <span>IP inicial / atual</span>
            <span>Dispositivo</span>
            <span>Última atividade</span>
            <span>Expira em</span>
            <span>Ação</span>
          </div>
          {(!sessionsData || sessionsData.sessions.length === 0) ? (
            <p className="panelNote muted">Nenhuma sessão ativa encontrada.</p>
          ) : (
            sessionsData.sessions.map((s) => (
              <div key={s.session_id} className="row securitySessionRow">
                <div>
                  <strong className="mono">{s.username}</strong>{' '}
                  {s.is_current && <i className="status healthy">Sessão atual</i>}
                  <div className="small">{s.is_admin ? 'Administrador' : s.profile_name || 'Usuário'}</div>
                </div>
                <div>
                  <div className="mono">{s.last_ip || s.ip_address || '—'}</div>
                  {s.ip_changed && (
                    <div className="small securityWarnInline">
                      <AlertTriangle size={12} /> Mudou de {s.ip_address}
                    </div>
                  )}
                </div>
                <span className="small" title={s.user_agent}>
                  {summarizeUa(s.user_agent)}
                </span>
                <span className="small">
                  <Clock size={12} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                  {fmtDate(s.last_seen_at ?? s.created_at)}
                </span>
                <span className="small">{fmtDate(s.expires_at)}</span>
                <span className="rowActions">
                  <button
                    type="button"
                    className="iconButton danger"
                    title="Encerrar sessão"
                    disabled={busy}
                    onClick={() => void revokeSession(s)}
                  >
                    <LogOut size={13} />
                  </button>
                </span>
              </div>
            ))
          )}
        </section>
      )}

      {/* TAB 3: BLOCK AUDIT EVENTS */}
      {tab === 'audit' && (
        <section className="panel">
          <div className="panelHeader">
            <h2>Tentativas Bloqueadas Recentes</h2>
            <span className="small">Últimos {events.length} evento(s) registrados (retenção de 2.000)</span>
          </div>
          <div className="row head securityAuditRow">
            <span>Data / Hora</span>
            <span>IP Cliente</span>
            <span>Escopo</span>
            <span>Requisição</span>
            <span>Motivo</span>
            <span>Ação rápida</span>
          </div>
          {events.length === 0 ? (
            <p className="panelNote muted">Nenhuma tentativa bloqueada registrada até o momento.</p>
          ) : (
            events.map((ev) => (
              <div key={ev.event_id} className="row securityAuditRow">
                <span className="small">{fmtDate(ev.created_at)}</span>
                <span className="mono">{ev.client_ip}</span>
                <span className="mono">{ev.scope.toUpperCase()}</span>
                <span className="mono small" title={ev.path}>
                  {ev.method} {ev.path}
                </span>
                <span className="mono small">{ev.reason}</span>
                <span className="rowActions">
                  <button
                    type="button"
                    className="iconButton"
                    title={`Liberar ${ev.client_ip} no escopo ${ev.scope}`}
                    disabled={busy}
                    onClick={() =>
                      void (async () => {
                        const targetScope: RuleScope =
                          ev.scope === 'llm' || ev.scope === 'mcp' || ev.scope === 'admin' ? ev.scope : 'llm';
                        const ok = await onConfirm(
                          'Liberar IP na Allowlist',
                          `Deseja permitir acesso de ${ev.client_ip} no escopo ${targetScope.toUpperCase()}?`,
                          'Liberar IP',
                          false,
                        );
                        if (!ok) return;
                        await addRule({
                          cidr: ev.client_ip,
                          action: 'allow',
                          scope: targetScope,
                          description: `Liberado via auditoria (${ev.path})`,
                        });
                      })()
                    }
                  >
                    <CheckCircle2 size={13} />
                  </button>
                  <button
                    type="button"
                    className="iconButton danger"
                    title={`Bloquear ${ev.client_ip} em todos os escopos`}
                    disabled={busy}
                    onClick={() =>
                      void (async () => {
                        const ok = await onConfirm(
                          'Bloquear IP permanentemente',
                          `Deseja adicionar regra DENY permanente para ${ev.client_ip} em TODOS os escopos?`,
                          'Bloquear IP',
                          true,
                        );
                        if (!ok) return;
                        await addRule({
                          cidr: ev.client_ip,
                          action: 'deny',
                          scope: 'all',
                          description: `Bloqueio permanente via auditoria (${ev.path})`,
                        });
                      })()
                    }
                  >
                    <Ban size={13} />
                  </button>
                </span>
              </div>
            ))
          )}
        </section>
      )}
    </div>
  );
}
