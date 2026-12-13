import test from 'node:test';
import assert from 'node:assert/strict';
import { extractEntryFromHtml, isNewVersionAvailable } from '../src/appVersion.ts';

test('extractEntryFromHtml reads Vite hashed module script regardless of attribute order', () => {
  const html1 = '<head><script type="module" crossorigin src="/assets/index-BhzAml0N.js"></script></head>';
  const html2 = '<head><script crossorigin src="/assets/index-NewHash1.js" type="module"></script></head>';
  const devHtml = '<body><script type="module" src="/src/main.tsx"></script></body>';

  assert.equal(extractEntryFromHtml(html1), '/assets/index-BhzAml0N.js');
  assert.equal(extractEntryFromHtml(html2), '/assets/index-NewHash1.js');
  assert.equal(extractEntryFromHtml(devHtml), null);
});

test('isNewVersionAvailable detects changed bundle hash and ignores errors or dev mode', async () => {
  const mockFetch = (html, ok = true) => async () => ({ ok, text: async () => html });

  assert.equal(
    await isNewVersionAvailable(
      mockFetch('<script type="module" src="/assets/index-NewHash2.js"></script>'),
      '/assets/index-OldHash1.js',
    ),
    true,
  );
  assert.equal(
    await isNewVersionAvailable(
      mockFetch('<script type="module" src="/assets/index-OldHash1.js"></script>'),
      '/assets/index-OldHash1.js',
    ),
    false,
  );
  assert.equal(
    await isNewVersionAvailable(mockFetch('', false), '/assets/index-OldHash1.js'),
    false,
  );
  assert.equal(
    await isNewVersionAvailable(async () => { throw new Error('offline'); }, '/assets/index-OldHash1.js'),
    false,
  );
  assert.equal(
    await isNewVersionAvailable(mockFetch('<script type="module" src="/assets/index-NewHash2.js"></script>'), null),
    false,
  );
});
