// Behaviour tests for www/wall.html: smart list multi-select, bulk actions, live refresh.
import test from 'node:test';
import assert from 'node:assert/strict';
import { loadPage } from './harness.mjs';

const RECIPES = [
  { k: 'bliny', t: 'Блины на сыворотке', s: '4', tm: { total: '35 min' }, tg: ['russian'], cu: 'Russian', i: [['сыворотка', '500', 'ml', 0]], st: ['шаг'] },
  { k: 'panir', t: 'Панир', s: '2', tm: { total: '30 min' }, tg: ['indian'], cu: 'Indian', i: [['молоко', '2', 'l', 0]], st: ['шаг'] },
];
const MATCH = { ts: 'm1', in_stock_products: 48, recipes: { bliny: { h: 1, t: 7, p: 14 }, panir: { h: 2, t: 3, p: 80 } } };

async function openWall(t, store) {
  const data = store || { recipes: structuredClone(RECIPES), match: structuredClone(MATCH) };
  const page = await loadPage('wall.html', {
    routes: {
      'recipes.json': () => data.recipes,
      'recipes_wall.json': () => data.recipes.map((r) => ({ k: r.k, t: r.t, tm: r.tm, i: r.i })),
      'match.json': () => data.match,
      'stock.json': { items: [] },
      'products.json': [],
      'version.json': { v: 'test' },
      'week_menu.json': { days: {} },
      'last_add.json': {}, 'cooking.json': {}, 'cook_timers.json': {}, 'shopping_meta.json': {},
      'recipe_idea.json': {}, 'audit.json': {}, 'baby.json': {}, 'wall_card.json': {},
      'wall-token.txt': '', 'announce.json': {},
      'todo.shopping_list': {},
    },
  });
  t.after(() => page.dom.window.close());
  page.store = data;
  return page;
}

function setSmart(win, stock, shopping) {
  win.eval(`SNAP.stock = ${JSON.stringify(stock)}; SNAP.shopping = ${JSON.stringify(shopping)}; renderSmartList();`);
}
const rowByText = (doc, text) => [...doc.querySelectorAll('#smartList .srow')].find((r) => r.textContent.includes(text));
const tick = (doc, text) => rowByText(doc, text).querySelector('.srow-tick');

test('wall: smart list renders empty state and hides the selection bar', async (t) => {
  const { win, doc, errors } = await openWall(t);
  assert.deepEqual(errors, []);
  setSmart(win, [], []);
  assert.ok(doc.querySelector('#smartList .smart-empty'));
  assert.equal(doc.getElementById('selBar').hidden, true);
});

test('wall: ticking rows selects them and shows combined actions', async (t) => {
  const { win, doc } = await openWall(t);
  setSmart(win, [{ id: 1, name: 'Молоко', a: 1, d: 1 }], [{ t: 'Хлеб', done: false, uid: 'u1' }]);
  assert.equal(doc.querySelectorAll('#smartList .srow').length, 2);
  tick(doc, 'Молоко').click();
  assert.equal(doc.getElementById('selBar').hidden, false);
  assert.equal(doc.getElementById('selN').textContent, 'Выбрано: 1');
  assert.equal(doc.getElementById('selShop').hidden, false);
  tick(doc, 'Хлеб').click();
  assert.equal(doc.getElementById('selN').textContent, 'Выбрано: 2');
  assert.equal(doc.querySelectorAll('#smartList .srow.sel').length, 2);
  const selTick = tick(doc, 'Хлеб');
  assert.equal(selTick.textContent, '✓');
  assert.equal(selTick.getAttribute('aria-pressed'), 'true');
  // second tap unselects
  selTick.click();
  assert.equal(doc.getElementById('selN').textContent, 'Выбрано: 1');
  assert.equal(rowByText(doc, 'Хлеб').classList.contains('sel'), false);
});

test('wall: only shopping rows selected hides the bulk shopping button', async (t) => {
  const { win, doc } = await openWall(t);
  setSmart(win, [{ id: 1, name: 'Молоко', a: 1, d: 1 }], [{ t: 'Хлеб', done: false, uid: 'u1' }]);
  tick(doc, 'Хлеб').click();
  assert.equal(doc.getElementById('selBar').hidden, false);
  assert.equal(doc.getElementById('selShop').hidden, true);
  assert.equal(doc.getElementById('selRecipe').hidden, false);
});

test('wall: bulk shopping adds expired items and marks rows as in list', async (t) => {
  const { win, doc } = await openWall(t);
  setSmart(win, [{ id: 1, name: 'Молоко', a: 1, d: 1 }], [{ t: 'Хлеб', done: false, uid: 'u1' }]);
  tick(doc, 'Молоко').click();
  doc.getElementById('selShop').click();
  const shop = JSON.parse(win.eval('JSON.stringify(SNAP.shopping)'));
  assert.deepEqual(shop.map((s) => s.t), ['Хлеб', 'Молоко']);
  assert.equal(doc.getElementById('selBar').hidden, true);
  const row = rowByText(doc, 'Молоко');
  assert.ok(row.classList.contains('dimmed'));
  assert.ok(row.textContent.includes('в списке'));
});

test('wall: combined recipe idea sends all selected names and clears the bar', async (t) => {
  const { win, doc } = await openWall(t);
  setSmart(win, [{ id: 1, name: 'Молоко', a: 1, d: 1 }], [{ t: 'Хлеб', done: false, uid: 'u1' }]);
  win.eval('window.__wish = null; ideaStart = function(w){ window.__wish = w; };');
  tick(doc, 'Молоко').click();
  tick(doc, 'Хлеб').click();
  doc.getElementById('selRecipe').click();
  assert.equal(win.eval('window.__wish'), 'что приготовить из Молоко, Хлеб');
  assert.equal(doc.getElementById('selBar').hidden, true);
  assert.equal(doc.querySelectorAll('#smartList .srow.sel').length, 0);
});

test('wall: clear button drops the selection', async (t) => {
  const { win, doc } = await openWall(t);
  setSmart(win, [{ id: 1, name: 'Молоко', a: 1, d: 1 }], []);
  tick(doc, 'Молоко').click();
  assert.equal(doc.getElementById('selBar').hidden, false);
  doc.getElementById('selClear').click();
  assert.equal(doc.getElementById('selBar').hidden, true);
  assert.equal(doc.querySelectorAll('#smartList .srow.sel').length, 0);
});

test('wall: refreshRecipesLight picks up new recipes and match scores', async (t) => {
  const { win, store } = await openWall(t);
  const before = win.eval('JSON.stringify({count: SNAP.recipeCount, rows: SNAP.recipes.map(r => r.t)})');
  assert.ok(JSON.parse(before).rows.includes('Панир'));
  store.recipes.push({ k: 'novyy', t: 'Новый суп', s: '2', tm: { total: '20 min' }, tg: [], cu: 'Russian', i: [], st: ['шаг'] });
  store.match = { ts: 'm2', in_stock_products: 48, recipes: { novyy: { h: 5, t: 1, p: 90 }, bliny: { h: 1, t: 7, p: 14 } } };
  await win.eval('refreshRecipesLight()');
  const after = JSON.parse(win.eval('JSON.stringify({count: SNAP.recipeCount, rows: SNAP.recipes.map(r => r.t)})'));
  assert.equal(after.count, 2);
  assert.equal(after.rows[0], 'Новый суп');
});


test('wall: polling revalidates big JSON with ETag and pauses while the screen is off', async (t) => {
  const { win } = await openWall(t);
  const calls = [];
  win.eval(`_ETAG.match = '"m-etag"'; _ETAG.recipes = '"r-etag"';`);
  win.fetch = (url, init) => {
    const u = String(url);
    calls.push({ url: u, h: (init && init.headers) || {} });
    if (u.includes('match.json')) {
      // unchanged match: 304, zero body
      return Promise.resolve({ status: 304, ok: false, headers: { get: () => null }, json: async () => { throw new Error('must not parse 304'); } });
    }
    throw new Error('recipes.json must not be fetched when match is unchanged: ' + u);
  };
  await win.eval('refreshRecipesLight()');
  assert.equal(calls.length, 1);
  assert.ok(calls[0].url.includes('match.json'));
  assert.equal(calls[0].h['If-None-Match'], '"m-etag"');

  // screen off in HA states -> no request at all
  calls.length = 0;
  win.eval('HA.states = HA.states || {}; HA.states["sensor.kitchen_wall_screen"] = { state: "off" };');
  await win.eval('refreshRecipesLight()');
  assert.equal(calls.length, 0);
  win.eval('HA.states["sensor.kitchen_wall_screen"] = { state: "on" };');

  // match changed (ts new) -> recipe revalidation is requested with its own ETag
  win.fetch = (url, init) => {
    const u = String(url);
    calls.push({ url: u, h: (init && init.headers) || {} });
    if (u.includes('match.json')) {
      return Promise.resolve({ status: 200, ok: true, headers: { get: () => '"m2"' },
        json: async () => ({ ts: 'm2', recipes: { bliny: { h: 1, t: 7, p: 14 }, panir: { h: 2, t: 3, p: 80 } } }) });
    }
    if (u.includes('recipes.json')) {
      return Promise.resolve({ status: 304, ok: false, headers: { get: () => null }, json: async () => { throw new Error('no parse'); } });
    }
    return Promise.resolve({ status: 404, ok: false, headers: { get: () => null }, json: async () => null });
  };
  calls.length = 0;
  await win.eval('refreshRecipesLight()');
  assert.ok(calls.some((c) => c.url.includes('recipes.json') && c.h['If-None-Match'] === '"r-etag"'), JSON.stringify(calls));
  assert.equal(win.eval('_matchSig'), 'm2');
});

test('wall: map and storage iframes load lazily on demand', async (t) => {
  const { win, doc } = await openWall(t);
  const mapFrame = doc.querySelector('#scr-map iframe');
  const storageFrame = doc.getElementById('storageFrame');
  assert.equal(mapFrame.getAttribute('src'), null);
  assert.equal(mapFrame.getAttribute('data-src'), 'map.html');
  assert.equal(storageFrame.getAttribute('src'), null);
  assert.equal(storageFrame.getAttribute('data-src'), 'storage.html');
  win.eval("show('storage')");
  assert.ok(storageFrame.getAttribute('src').startsWith('storage.html'));
  win.eval("show('map')");
  assert.ok(mapFrame.getAttribute('src').startsWith('map.html'));
});


test('wall: recipe title lists reuse the loaded catalog instead of refetching recipes.json', async (t) => {
  const { win } = await openWall(t);
  win.eval("window._allRecipes = null; _cookRecipes = null; SNAP.recipeCatalog = { panir: { k: 'panir', t: 'Панир' }, bliny: { k: 'bliny', t: 'Блины' } };");
  win.fetch = () => { throw new Error('must not fetch recipes.json when the catalog is already loaded'); };
  const titles = await win.eval('ensureAllRecipes()');
  assert.deepEqual(Array.from(titles), ['Блины', 'Панир']);
  const recipes = await win.eval('ensureCookRecipes()');
  assert.equal(Array.from(recipes).length, 2);
});


test('wall: live catalog loads recipes_wall.json and never requests full recipes.json', async (t) => {
  const page = await openWall(t);
  const { win, calls } = page;
  win.fetch = (url, init) => {
    calls.push({ url: String(url), method: (init && init.method) || 'GET' });
    const u = String(url);
    if (u.includes('recipes_wall.json')) return Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: async () => [{ k: 'bliny', t: 'Блины', tm: { total: '35 min' }, i: [['мука', '200', 'g', 0]] }] });
    if (u.includes('match.json')) return Promise.resolve({ ok: true, status: 200, headers: { get: () => null }, json: async () => ({ ts: 'm2', recipes: { bliny: { h: 1, t: 7, p: 14 } } }) });
    if (u.includes('stock.json')) return Promise.resolve({ ok: true, status: 200, json: async () => ({ items: [] }) });
    if (u.includes('version.json')) return Promise.resolve({ ok: true, status: 200, json: async () => ({ v: 'test' }) });
    return Promise.resolve({ ok: true, status: 200, json: async () => ({}) });
  };
  await win.eval('loadLive()');
  assert.ok(calls.some((c) => c.url.includes('recipes_wall.json')));
  assert.ok(!calls.some((c) => /\/recipes\.json/.test(c.url)), 'full recipes.json must not be fetched by the wall');
  const t1 = win.eval('SNAP.recipeCatalog.bliny.t');
  assert.equal(t1, 'Блины');
});


test('wall: five-tab nav keeps apps/media/settings in the More sheet and dims the mascot for sheets', async (t) => {
  const { win, doc } = await openWall(t);
  const nav = [...doc.querySelectorAll('#nav button')];
  assert.deepEqual(nav.map((b) => b.dataset.scr), ['kitchen', 'baby', 'storage', 'map', 'more']);
  assert.equal(doc.querySelectorAll('#top .iconbtn').length, 3);
  assert.ok(doc.querySelector('#moreMenu #btnFx'));
  assert.ok(doc.querySelector('#moreMenu #btnHelp'));
  nav[4].click();
  assert.equal(doc.getElementById('moreMenu').hidden, false);
  doc.querySelector('#moreMenu .more-item[data-go="apps"]').click();
  assert.equal(doc.getElementById('moreMenu').hidden, true);
  assert.ok(doc.getElementById('scr-apps').classList.contains('on'));
  assert.ok(doc.querySelector('#nav button[data-scr="more"]').classList.contains('on'));
  win.eval("show('settings')");
  assert.ok(doc.querySelector('#nav button[data-scr="more"]').classList.contains('on'));
  win.eval("document.body.classList.remove('sheet-open'); document.getElementById('expireSheet').classList.add('on'); syncSheetDim();");
  assert.ok(doc.body.classList.contains('sheet-open'));
});
