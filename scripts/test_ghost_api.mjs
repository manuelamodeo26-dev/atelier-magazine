import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';

// Exercise the actual Edge Function handler with mocked auth, RPCs and AI
// providers. No network, secrets, quotas or Supabase records are used.
const source = readFileSync(new URL('../supabase/functions/atelier-ghost/index.ts', import.meta.url), 'utf8')
  .replace(/^import .*edge-runtime.*;\n/m, '');
const js = stripTypeScriptTypes(source, { mode: 'transform' });
let scenario = 0;
const okAnalysis = { risk: 'low', summary: 'Analisi di prova', findings: ['Punto verificabile'], recommendation: 'Controlla la fonte', requires_human_review: false };
const json = (body, status = 200, headers = {}) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json', ...headers } });
async function setup({ slot = true, quota = true, provider = 'groq', admin = false } = {}) {
  const calls = [];
  let handler;
  const env = { SUPABASE_URL: 'https://example.test', SUPABASE_ANON_KEY: 'test', SUPABASE_SERVICE_ROLE_KEY: 'test', GROQ_API_KEY: 'test', GEMINI_API_KEY: 'test' };
  globalThis.Deno = { env: { get: key => env[key] }, serve: fn => { handler = fn; } };
  globalThis.fetch = async (target, options) => {
    const url = new URL(target);
    const path = url.pathname;
    calls.push({ host: url.hostname, path, body: options?.body ? JSON.parse(options.body) : null });
    if (path === '/auth/v1/user') return json({ id: 'user-test', app_metadata: { role: admin ? 'admin' : 'member' } });
    if (path.endsWith('/acquire_ghost_slot')) return json({ allowed: slot, reason: 'concurrency_limit', retry_after_seconds: 30 });
    if (path.endsWith('/consume_ghost_quota')) return json({ allowed: quota, reason: 'user_daily', retry_after_seconds: 86400 });
    if (path.endsWith('/release_ghost_slot')) return json(true);
    if (url.hostname === 'api.groq.com') {
      if (provider === 'groq' || (provider === 'secondary' && calls.at(-1).body.model === 'openai/gpt-oss-20b')) {
        return json({ choices: [{ message: { content: JSON.stringify(okAnalysis) } }] });
      }
      return json({ error: 'rate limited' }, 429, { 'Retry-After': '120' });
    }
    if (url.hostname === 'generativelanguage.googleapis.com') {
      if (provider === 'gemini') return json({ candidates: [{ content: { parts: [{ text: JSON.stringify(okAnalysis) }] } }] });
      return json({ error: 'busy' }, 503, { 'Retry-After': '120' });
    }
    throw new Error('Unexpected mocked endpoint: ' + path);
  };
  await import('data:text/javascript;base64,' + Buffer.from(js + '\n// scenario ' + (++scenario)).toString('base64'));
  const request = (task = 'review_content', content = 'Testo di prova.') => handler(new Request('https://example.test/ghost', {
    method: 'POST', headers: { Authorization: 'Bearer test', 'Content-Type': 'application/json' }, body: JSON.stringify({ task, content }),
  }));
  return { calls, request };
}
{
  const { calls, request } = await setup({ slot: false });
  assert.equal((await request()).status, 429);
  assert.equal(calls.some(c => c.path.endsWith('/consume_ghost_quota')), false);
}
{
  const { calls, request } = await setup({ quota: false });
  const response = await request();
  assert.equal(response.status, 429);
  assert.equal(response.headers.get('Retry-After'), '86400');
  assert.equal(calls.at(-1).path.endsWith('/release_ghost_slot'), true);
}
{
  const { calls, request } = await setup();
  assert.equal((await request('site_diagnostic')).status, 403);
  assert.equal(calls.length, 1);
  assert.equal((await request('review_content', 'x'.repeat(65000))).status, 413);
}
{
  const { calls, request } = await setup({ provider: 'gemini' });
  const first = await request();
  assert.equal(first.status, 200);
  assert.deepEqual((await first.json()).analysis, okAnalysis);
  assert.equal(calls.find(c => c.host === 'api.groq.com').body.max_completion_tokens, 2600);
  assert.equal(calls.find(c => c.host === 'generativelanguage.googleapis.com').body.generationConfig.maxOutputTokens, 3072);
  const before = calls.filter(c => c.host === 'api.groq.com').length;
  assert.equal((await request()).status, 200);
  assert.equal(calls.filter(c => c.host === 'api.groq.com').length, before);
}
{
  const { calls, request } = await setup({ provider: 'secondary' });
  assert.equal((await request()).status, 200);
  assert.equal(calls.filter(c => c.host === 'api.groq.com').at(-1).body.model, 'openai/gpt-oss-20b');
}
{
  const { calls, request } = await setup({ provider: 'unavailable' });
  const first = await request();
  assert.equal(first.status, 503);
  assert.ok(Number(first.headers.get('Retry-After')) > 0);
  const count = calls.length;
  assert.equal((await request()).status, 503);
  assert.equal(calls.length, count + 1); // only authentication, no quota or AI calls
}
console.log('Ghost API: 6 scenari simulati superati.');
