/**
 * Darckware App Update Detection Standard (web-app/docs/APP_UPDATE_BANNER_STANDARD.md).
 *
 * Compares the currently running Vite content-hashed entry script against a
 * fresh `no-store` fetch of `/` (served with Cache-Control: no-cache by FastAPI).
 * In `vite dev` there is no `/assets/` hashed entry, so it never false-positives.
 */

const ENTRY_SELECTOR = 'script[type="module"][src*="/assets/"]';

export function extractEntryFromHtml(html: string): string | null {
  const match =
    html.match(/<script\b[^>]*type=["']module["'][^>]*src=["']([^"']*\/assets\/[^"']+)["']/i) ??
    html.match(/<script\b[^>]*src=["']([^"']*\/assets\/[^"']+)["'][^>]*type=["']module["']/i);
  if (!match) return null;
  try {
    return new URL(match[1], 'http://local').pathname;
  } catch {
    return match[1];
  }
}

export function currentEntryPath(doc: Document | undefined = typeof document !== 'undefined' ? document : undefined): string | null {
  if (!doc) return null;
  const src = doc.querySelector<HTMLScriptElement>(ENTRY_SELECTOR)?.getAttribute('src');
  if (!src) return null;
  try {
    const base = typeof window !== 'undefined' ? window.location.href : 'http://local';
    return new URL(src, base).pathname;
  } catch {
    return src;
  }
}

export async function isNewVersionAvailable(
  fetchImpl: typeof fetch = fetch,
  current: string | null = currentEntryPath(),
): Promise<boolean> {
  if (!current) return false;
  try {
    const res = await fetchImpl('/', { cache: 'no-store', credentials: 'same-origin' });
    if (!res.ok) return false;
    const latest = extractEntryFromHtml(await res.text());
    return latest !== null && latest !== current;
  } catch {
    return false;
  }
}
