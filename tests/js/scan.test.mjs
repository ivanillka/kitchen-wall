// Behaviour tests for www/scan.html: add to shopping list from the product sheet and the after-bar.
import test from 'node:test';
import assert from 'node:assert/strict';
import { loadPage, sleep } from './harness.mjs';

async function openScan(t, shopStatus = 200) {
  const page = await loadPage('scan.html', {
    routes: {
      'kitchen_shopping_add_': shopStatus === 200 ? { ok: true } : { __status: shopStatus, __body: { error: 'no' } },
      'kitchen.json': {}, 'stock.json': { items: [] }, 'products.json': [], 'stats.json': {},
      'vision.json': {}, 'last_add.json': {}, 'audit.json': {}, 'fridge.json': {}, 'product_fix.json': {},
      'scan_history.json': {}, 'nutrition.json': {}, 'match.json': { recipes: {} },
    },
  });
  t.after(() => page.dom.window.close());
  return page;
}

test('scan: product sheet adds the current product to the shopping list', async (t) => {
  const { win, doc, calls, errors } = await openScan(t, 200);
  assert.deepEqual(errors, []);
  assert.equal(doc.getElementById('actShop').hidden, true);
  win.eval("current = { name: 'Майонез' };");
  doc.getElementById('actShop').click();
  await sleep(30);
  const hit = calls.find((c) => c.url.includes('kitchen_shopping_add_'));
  assert.ok(hit, 'shopping webhook was called');
  assert.equal(hit.method, 'POST');
  assert.deepEqual(JSON.parse(hit.body), { item: 'Майонез', by: 'scanner', recipe: '' });
  assert.equal(doc.getElementById('sres').textContent, '✓ В списке покупок: Майонез');
  assert.equal(doc.getElementById('actShop').textContent, '✓ В списке');
});

test('scan: shopping webhook failure is reported and leaves the button usable', async (t) => {
  const { win, doc } = await openScan(t, 404);
  win.eval("current = { name: 'Майонез' };");
  doc.getElementById('actShop').click();
  await sleep(30);
  assert.equal(doc.getElementById('sres').textContent, 'Не добавилось: webhook 404');
  assert.equal(doc.getElementById('actShop').textContent, '🛒 В список');
});

test('scan: after-bar "add to shopping" works and reports failure', async (t) => {
  const ok = await openScan(t, 200);
  const b = ok.doc.getElementById('afterShop');
  b.dataset.name = 'Сыр';
  b.hidden = false;
  b.click();
  await sleep(30);
  assert.equal(b.textContent, '✓ В списке покупок');
  const hit = ok.calls.find((c) => c.url.includes('kitchen_shopping_add_'));
  assert.deepEqual(JSON.parse(hit.body), { item: 'Сыр', by: 'scanner', recipe: '' });

  const fail = await openScan(t, 404);
  const b2 = fail.doc.getElementById('afterShop');
  b2.dataset.name = 'Сыр';
  b2.hidden = false;
  b2.click();
  await sleep(30);
  assert.equal(b2.textContent, '🛒 Не вышло, ещё раз');
  assert.equal(b2.disabled, false);
});
