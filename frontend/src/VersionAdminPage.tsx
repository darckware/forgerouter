import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  ExternalLink,
  GitBranch,
  GitCommitHorizontal,
  Layers,
  Loader2,
  RefreshCw,
  Server,
  ShieldCheck,
  Tag,
  Terminal,
} from 'lucide-react';
import { isNewVersionAvailable } from './appVersion';

type FetchJson = (url: string, init?: RequestInit) => Promise<any>;

export type VersionComponent = {
  id: string;
  name: string;
  version: string;
  detail: string;
  status: 'operational' | 'degraded' | string;
};

export type ChangelogSection = {
  title: string;
  items: string[];
};

export type ChangelogRelease = {
  version: string;
  date: string | null;
  sections: ChangelogSection[];
};

export type SystemVersionPayload = {
  app_version: string;
  git_sha: string;
  git_commit_url: string | null;
  build_date: string;
  postgres_version: string | null;
  latest_migration_bundled: string | null;
  migrations_bundled_count?: number;
  github_repo_url: string;
  release_date?: string | null;
  environment?: string;
  python_version?: string;
  components?: VersionComponent[];
  changelog?: ChangelogRelease[];
};

function formatBuildDate(iso: string | null | undefined): string {
  if (!iso || iso === 'unknown') return 'build local';
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return iso;
  return parsed.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatReleaseDate(dateStr: string | null | undefined): string {
  if (!dateStr) return 'sem data';
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr);
  if (!match) return dateStr;
  return `${match[3]}/${match[2]}/${match[1]}`;
}

function sectionBadgeClass(title: string): string {
  const lower = title.toLowerCase();
  if (lower.includes('seguran')) return 'versionTagSecurity';
  if (lower.includes('adicion')) return 'versionTagAdded';
  if (lower.includes('corrig')) return 'versionTagFixed';
  return 'versionTagChanged';
}

export function VersionAdminPage({ fetchJson }: { fetchJson: FetchJson }) {
  const [data, setData] = useState<SystemVersionPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bundleUpdateAvailable, setBundleUpdateAvailable] = useState(false);
  const [lastCheck, setLastCheck] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const frontendVersion = __APP_VERSION__;

  const load = useCallback(async (isManual = false) => {
    if (isManual) {
      setChecking(true);
      setNotice(null);
    } else {
      setLoading(true);
    }
    setError(null);
    try {
      const [payload, hasBundleUpdate] = await Promise.all([
        fetchJson('/admin/system/version') as Promise<SystemVersionPayload>,
        isNewVersionAvailable(),
      ]);
      setData(payload);
      setBundleUpdateAvailable(hasBundleUpdate);
      setLastCheck(new Date().toLocaleTimeString('pt-BR'));
      if (isManual) {
        if (hasBundleUpdate || (payload.app_version !== 'unknown' && payload.app_version !== frontendVersion)) {
          setNotice('Nova versão detectada em execução no servidor. Recarregue o navegador para sincronizar o painel.');
        } else {
          setNotice(`Tudo sincronizado — backend e painel operando em v${payload.app_version}.`);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao carregar metadados de versão.');
    } finally {
      setLoading(false);
      setChecking(false);
    }
  }, [fetchJson, frontendVersion]);

  useEffect(() => {
    void load(false);
  }, [load]);

  const backendVersion = data?.app_version ?? frontendVersion;
  const hasVersionDrift = Boolean(data && data.app_version !== 'unknown' && data.app_version !== frontendVersion);
  const needsReload = hasVersionDrift || bundleUpdateAvailable;
  const components = data?.components ?? [];
  const changelog = data?.changelog ?? [];

  return (
    <>
      <header className="pageHeader">
        <div>
          <h1>Controle de Versões</h1>
          <p className="subtitle">
            Governança SemVer do ForgeRouter — paridade entre backend, bundle web, imagem Docker, migrations SQL e histórico oficial de releases.
          </p>
        </div>
        <div className="actions">
          {lastCheck && <span className="muted small">Checado às {lastCheck}</span>}
          <button
            type="button"
            className="button secondary"
            disabled={loading || checking}
            onClick={() => void load(true)}
          >
            {checking ? <Loader2 size={14} className="spin" /> : <RefreshCw size={14} />}
            {checking ? 'Verificando…' : 'Verificar atualização'}
          </button>
          {needsReload && (
            <button type="button" className="button" onClick={() => window.location.reload()}>
              <RefreshCw size={14} /> Recarregar painel
            </button>
          )}
        </div>
      </header>

      {error && <div className="alert">{error}</div>}
      {notice && (
        <div className="securityNotice">
          <CheckCircle2 size={15} />
          <span>{notice}</span>
        </div>
      )}
      {needsReload && (
        <div className="alert">
          <AlertTriangle size={16} />
          <span>
            <b>Divergência detectada:</b> o navegador está carregando o bundle <code className="mono">v{frontendVersion}</code>,
            enquanto o servidor reporta <code className="mono">v{backendVersion}</code>. Recarregue a página para evitar tela desatualizada.
          </span>
        </div>
      )}

      <section className="securityKpis">
        <div className="metric">
          <div className="metricIcon"><Tag size={16} /></div>
          <span>Versão Backend</span>
          <strong className="mono">v{backendVersion}</strong>
          <span className="muted small">Release {formatReleaseDate(data?.release_date)}</span>
        </div>
        <div className="metric">
          <div className={`metricIcon${needsReload ? ' warn' : ' ok'}`}>
            {needsReload ? <AlertTriangle size={16} /> : <CheckCircle2 size={16} />}
          </div>
          <span>Painel Web (SPA)</span>
          <strong className="mono">v{frontendVersion}</strong>
          <span className="muted small">{needsReload ? 'Atualização disponível' : 'Sincronizado com API'}</span>
        </div>
        <div className="metric">
          <div className="metricIcon"><GitCommitHorizontal size={16} /></div>
          <span>Commit & Build</span>
          <strong className="mono">
            {data?.git_commit_url ? (
              <a className="versionCommitLink" href={data.git_commit_url} target="_blank" rel="noreferrer">
                {data.git_sha} <ExternalLink size={12} />
              </a>
            ) : (
              data?.git_sha ?? 'unknown'
            )}
          </strong>
          <span className="muted small">{formatBuildDate(data?.build_date)}</span>
        </div>
        <div className="metric">
          <div className="metricIcon"><Database size={16} /></div>
          <span>Schema & Migrations</span>
          <strong>{data?.migrations_bundled_count ?? '—'} SQL</strong>
          <span className="muted small mono versionEllipsis" title={data?.latest_migration_bundled ?? undefined}>
            {data?.latest_migration_bundled ?? 'nenhuma'}
          </span>
        </div>
      </section>

      <section className="panel">
        <div className="panelHeader">
          <h2><Server size={15} /> Componentes & Integridade da Implantação</h2>
          <div className="panelMeta">
            <span>ambiente: {data?.environment ?? 'production'} · Python {data?.python_version ?? '3.12'}</span>
          </div>
        </div>
        <div className="table">
          <div className="row versionCompRow head">
            <span>Componente</span>
            <span>Versão</span>
            <span>Detalhes</span>
            <span>Status</span>
          </div>
          <div className="tableScroll">
            {loading && !components.length && <p className="muted modelEmpty">Carregando componentes…</p>}
            {components.map((comp) => (
              <div className="row versionCompRow" key={comp.id}>
                <span><b>{comp.name}</b></span>
                <span className="mono">{comp.version}</span>
                <span className="small muted">{comp.detail}</span>
                <span>
                  <b className={`status ${comp.status === 'operational' ? 'healthy' : 'unhealthy'}`}>
                    {comp.status === 'operational' ? 'operacional' : 'degradado'}
                  </b>
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="panel">
        <div className="panelHeader">
          <h2><GitBranch size={15} /> Histórico de Releases (CHANGELOG)</h2>
          <div className="panelMeta">
            <span>{changelog.length} releases documentadas</span>
            {data?.github_repo_url && (
              <a className="inlineIconLink" href={data.github_repo_url} target="_blank" rel="noreferrer">
                <ExternalLink size={12} /> GitHub
              </a>
            )}
          </div>
        </div>
        <div className="versionTimeline">
          {loading && !changelog.length && <p className="muted">Carregando histórico de versões…</p>}
          {!loading && !changelog.length && (
            <p className="muted">Nenhuma release encontrada no arquivo CHANGELOG.md.</p>
          )}
          {changelog.map((release, idx) => {
            const isCurrent = release.version === backendVersion;
            return (
              <article className={`versionReleaseCard${isCurrent ? ' current' : ''}`} key={`${release.version}-${idx}`}>
                <div className="versionReleaseHead">
                  <div className="versionReleaseTitle">
                    <span className="mono versionPill">v{release.version}</span>
                    {isCurrent && (
                      <span className="status healthy">
                        <ShieldCheck size={11} /> Versão em execução
                      </span>
                    )}
                  </div>
                  <span className="muted small mono">{formatReleaseDate(release.date)}</span>
                </div>
                <div className="versionReleaseSections">
                  {release.sections.map((sec) => (
                    <div className="versionSectionBlock" key={sec.title}>
                      <span className={`versionSectionBadge ${sectionBadgeClass(sec.title)}`}>{sec.title}</span>
                      <ul className="versionBulletList">
                        {sec.items.map((item, itemIdx) => (
                          <li key={itemIdx}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </div>
              </article>
            );
          })}
        </div>
      </section>

      <section className="panel">
        <div className="panelHeader">
          <h2><Terminal size={15} /> Fluxo Canônico de Nova Release (SemVer)</h2>
          <div className="panelMeta">
            <span><Layers size={13} /> VERSION · pyproject.toml · frontend/package.json · CHANGELOG.md</span>
          </div>
        </div>
        <div className="versionCmdGrid">
          <div className="versionCmdBox">
            <span className="muted small">1. Incrementar versão sincronizada</span>
            <code className="mono">python3 scripts/bump_version.py patch --section Corrigido --note "Descrição"</code>
          </div>
          <div className="versionCmdBox">
            <span className="muted small">2. Verificar integridade dos arquivos</span>
            <code className="mono">python3 scripts/bump_version.py --check</code>
          </div>
          <div className="versionCmdBox">
            <span className="muted small">3. Gerar bundle SPA e imagem tagueada</span>
            <code className="mono">cd frontend && npm run build && cd .. && ./scripts/build.sh</code>
          </div>
        </div>
      </section>
    </>
  );
}
