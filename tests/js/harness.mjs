// Shared jsdom loader for the Kitchen Wall pages: inlines local scripts and stubs fetch.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { JSDOM, VirtualConsole } from 'jsdom';

const HERE = path.dirname(fileURLToPath(import.meta.url));
export const WWW = path.resolve(HERE, '..', '..', 'www');

export async function loadPage(name, opts = {}) {
  let html = fs.readFileSync(path.join(WWW, name), 'utf8');
  html = html.replace(/<script src="([^"?]+)(?:\?[^"]*)?"><\/script>/g, (m, src) => {
    const p = path.join(WWW, src);
    if (!src.includes('/') && fs.existsSync(p)) return `<script>${fs.readFileSync(p, 'utf8')}</script>`;
    return '';
  });
  const errors = [];
  const vc = new VirtualConsole();
  vc.on('jsdomError', (e) => errors.push(String((e && e.message) || e)));
  vc.on('error', (...a) => errors.push(a.map(String).join(' ')));
  const calls = [];
  const routes = opts.routes || {};
  const dom = new JSDOM(html, {
    url: opts.url || ('https://kitchen.test/kitchen/' + name),
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole: vc,
    beforeParse(win) {
      win.fetch = (url, init) => {
        const u = String(url);
        const method = (init && init.method) || 'GET';
        calls.push({ url: u, method, body: init && init.body });
        for (const [pat, handler] of Object.entries(routes)) {
          if (!u.includes(pat)) continue;
          const res = typeof handler === 'function' ? handler(u, init) : handler;
          if (res === undefined) continue;
          const body = res && res.__body !== undefined ? res.__body : res;
          const status = res && res.__status ? res.__status : 200;
          const text = typeof body === 'string' ? body : JSON.stringify(body);
          return Promise.resolve({
            ok: status >= 200 && status < 300,
            status,
            // network responses are fresh copies, never the store the test mutates later
            json: async () => (body && typeof body === 'object' ? structuredClone(body) : body),
            text: async () => text,
          });
        }
        return Promise.resolve({ ok: true, status: 200, json: async () => ({}), text: async () => '{}' });
      };
      win.scrollTo = () => {};
      win.alert = () => {};
      win.confirm = () => true;
      if (opts.beforeParse) opts.beforeParse(win);
    },
  });
  const win = dom.window;
  await new Promise((res) => {
    if (win.document.readyState === 'complete') res();
    else win.addEventListener('load', res);
  });
  await new Promise((r) => setTimeout(r, 30));
  return { dom, win, doc: win.document, errors, calls };
}

export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
