'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

(async () => {
  const handlers = {};
  const cached = new Map();
  const origin = 'https://example.com';
  const base = origin + '/atelier/';
  const key = value => new URL(typeof value === 'string' ? value : value.url, base).href;
  const cache = {
    addAll: async items => { for (const item of items) cached.set(key(item), new Response('preloaded')); },
    put: async (request, response) => cached.set(key(request), response),
    match: async request => cached.get(key(request))?.clone()
  };
  let online = true;
  vm.runInNewContext(fs.readFileSync('sw.js', 'utf8'), {
    URL, Response, Promise,
    caches: { open: async () => cache, keys: async () => [], delete: async () => true },
    self: { location: {origin}, addEventListener: (type, handler) => {handlers[type] = handler;},
      skipWaiting: async () => {}, clients: { claim: async () => {} } },
    fetch: async request => { if (!online) throw new Error('offline'); return new Response('fresh:' + request.url); }
  });
  const install = [];
  handlers.install({waitUntil(promise) {install.push(promise);}});
  await Promise.all(install);
  async function get(path, destination='', mode='cors') {
    const pending = [];
    let result;
    handlers.fetch({
      request: {method:'GET', url:base+path, destination, mode},
      waitUntil(promise) {pending.push(promise);},
      respondWith(promise) {result=promise;}
    });
    const response = await result;
    await Promise.all(pending);
    return response;
  }
  assert.equal(await (await get('style.css?v=1', 'style')).text(), 'fresh:'+base+'style.css?v=1');
  assert.equal(await (await get('data/articles.json?v=1')).text(), 'fresh:'+base+'data/articles.json?v=1');
  online=false;
  assert.equal(await (await get('style.css?v=2', 'style')).text(), 'fresh:'+base+'style.css?v=1');
  assert.equal(await (await get('data/articles.json?v=2')).text(), 'fresh:'+base+'data/articles.json?v=1');
  assert.equal(await (await get('article.html?id=foo', 'document', 'navigate')).text(), 'preloaded');
  assert.equal((await get('nonexistent.js', 'script')).status, 503);
  console.log('Service worker: cache versionata, fallback offline e archivio verificati.');
})().catch(error => {console.error(error);process.exitCode=1;});
