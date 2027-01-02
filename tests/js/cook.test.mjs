// Behaviour tests for www/cook.html: recipe list, search, filters, live refresh.
import test from 'node:test';
import assert from 'node:assert/strict';
import { loadPage, sleep } from './harness.mjs';

const RECIPES = [
  { k: 'bliny', t: 'Блины на сыворотке', s: '4', tm: { total: '35 min' }, tg: ['russian', 'quick'], cu: 'Russian',
    i: [['сыворотка', '500', 'ml', 0], ['мука', '200', 'g', 0]], st: ['шаг 1', 'шаг 2'] },
  { k: 'panir', t: 'Панир', s: '2', tm: { total: '30 min' }, tg: ['indian', 'cheese'], cu: 'Indian',
    i: [['молоко', '2', 'l', 0]], st: ['шаг 1', 'шаг 2'] },
];
const MATCH = { ts: 'm1', in_stock_products: 48, recipes: { bliny: { h: 1, t: 7, p: 14 } } };

async function openCook(t, store) {
  const data = store || { recipes: structuredClone(RECIPES), match: structuredClone(MATCH) };
  const page = await loadPage('cook.html', {
    routes: {
      'recipes.json': () => data.recipes,
      'match.json': () => data.match,
      'cook_timers.json': {}, 'last_add.json': {}, 'cook_state.json': {}, 'cook_cmd.json': {}, 'vision.json': {},
    },
  });
  t.after(() => page.dom.window.close());
  page.store = data;
  return page;
}

test('cook: list renders recipes, compact filter bar and no chip wall', async (t) => {
  const { win, doc, errors } = await openCook(t);
  assert.deepEqual(errors, []);
  assert.equal(win.eval('state.screen'), 'list');
  assert.equal(win.eval('R.length'), 2);
  assert.equal(doc.querySelectorAll('#rows .card').length, 2);
  assert.equal(doc.getElementById('fltN').textContent, '2 из 2');
  assert.equal(doc.getElementById('fltOpen').textContent, '🏷 Фильтры');
  assert.equal(doc.querySelectorAll('#view .chip').length, 0);
});

test('cook: listFiltered matches title, ingredient, tag, cuisine (case-insensitive)', async (t) => {
  const { win } = await openCook(t);
  const keys = (q, tag, cui) => win.eval(`(() => {
    state.q = ${JSON.stringify(q)}; state.tag = ${JSON.stringify(tag)}; state.cui = ${JSON.stringify(cui)};
    return listFiltered().map(r => r.k).join(',');
  })()`);
  assert.equal(keys('', '', ''), 'bliny,panir');
  assert.equal(keys('БЛИНЫ', '', ''), 'bliny');
  assert.equal(keys('молоко', '', ''), 'panir');
  assert.equal(keys('', 'quick', ''), 'bliny');
  assert.equal(keys('', '', 'Indian'), 'panir');
  assert.equal(keys('сыворотка', 'quick', 'Russian'), 'bliny');
  assert.equal(keys('сыворотка', 'indian', ''), '');
  assert.equal(keys('нетакого', '', ''), '');
});

test('cook: typing in search updates rows and counters', async (t) => {
  const { win, doc } = await openCook(t);
  const q = doc.getElementById('q');
  q.value = 'молоко';
  q.dispatchEvent(new win.Event('input', { bubbles: true }));
  assert.equal(win.eval('state.q'), 'молоко');
  assert.equal(doc.querySelectorAll('#rows .card').length, 1);
  assert.equal(doc.getElementById('fltN').textContent, '1 из 2');
  assert.equal(doc.getElementById('listFoot').textContent, '1 из 2 рецептов');
  q.value = 'нетакого';
  q.dispatchEvent(new win.Event('input', { bubbles: true }));
  assert.equal(doc.querySelectorAll('#rows .card').length, 0);
  assert.ok(doc.getElementById('rows').textContent.includes('Ничего не нашлось'));
});

test('cook: filter sheet selects tag and cuisine, shows active chips, resets', async (t) => {
  const { win, doc } = await openCook(t);
  doc.getElementById('fltOpen').click();
  assert.equal(doc.getElementById('fltsheet').hidden, false);
  assert.equal(doc.querySelectorAll('#chips .chip').length, win.eval('tags().length + 1'));
  assert.equal(doc.querySelectorAll('#cuichips .chip').length, win.eval('cuisines().length + 1'));
  assert.ok(win.eval('tags().length') >= 2);

  [...doc.querySelectorAll('#chips .chip')].find((b) => b.dataset.tag === 'quick').click();
  assert.equal(win.eval('state.tag'), 'quick');
  assert.equal(doc.querySelectorAll('#rows .card').length, 1);
  assert.equal(doc.getElementById('fltOpen').textContent, '🏷 Фильтры · 1');
  assert.ok(doc.getElementById('fltActive').textContent.includes('quick'));

  [...doc.querySelectorAll('#cuichips .chip')].find((b) => b.dataset.cui === 'Russian').click();
  assert.equal(doc.getElementById('fltOpen').textContent, '🏷 Фильтры · 2');
  doc.getElementById('fltDone').click();
  assert.equal(doc.getElementById('fltsheet').hidden, true);
  assert.equal(doc.querySelectorAll('#rows .card').length, 1);
  assert.equal(doc.getElementById('fltN').textContent, '1 из 2');

  doc.getElementById('fltOpen').click();
  doc.getElementById('fltReset').click();
  doc.getElementById('fltDone').click();
  assert.equal(win.eval('state.tag'), '');
  assert.equal(win.eval('state.cui'), '');
  assert.equal(doc.querySelectorAll('#rows .card').length, 2);
  assert.equal(doc.getElementById('fltOpen').textContent, '🏷 Фильтры');
  assert.equal(doc.getElementById('fltActive').textContent, '');
});

test('cook: active chip in the bar clears one filter', async (t) => {
  const { win, doc } = await openCook(t);
  win.eval('state.tag = "quick"; state.cui = "Russian"; renderList();');
  const chip = [...doc.querySelectorAll('#fltActive .chip')].find((b) => b.textContent.includes('Russian'));
  assert.ok(chip);
  chip.click();
  assert.equal(win.eval('state.cui'), '');
  assert.equal(win.eval('state.tag'), 'quick');
  assert.equal(doc.getElementById('fltOpen').textContent, '🏷 Фильтры · 1');
  assert.equal(doc.querySelectorAll('#rows .card').length, 1);
});

test('cook: recipesSig changes only when keys/count change', async (t) => {
  const { win } = await openCook(t);
  const same = win.eval(`recipesSig([{k:'a'},{k:'b'}]) === recipesSig([{k:'a'},{k:'b', t:'x'}])`);
  const diffKey = win.eval(`recipesSig([{k:'a'},{k:'b'}]) !== recipesSig([{k:'a'},{k:'c'}])`);
  const diffLen = win.eval(`recipesSig([{k:'a'}]) !== recipesSig([{k:'a'},{k:'b'}])`);
  assert.equal(same, true);
  assert.equal(diffKey, true);
  assert.equal(diffLen, true);
});

test('cook: refreshRecipes picks up a new recipe without reload', async (t) => {
  const { win, doc, store } = await openCook(t);
  store.recipes.push({ k: 'novyy', t: 'Новый суп', s: '2', tm: {}, tg: [], cu: 'Russian', i: [['вода', '1', 'l', 0]], st: ['шаг'] });
  const changed = await win.eval('refreshRecipes()');
  assert.equal(changed, true);
  assert.equal(win.eval('R.length'), 3);
  assert.equal(doc.querySelectorAll('#rows .card').length, 3);
  assert.equal(doc.getElementById('fltN').textContent, '3 из 3');
  assert.equal(await win.eval('refreshRecipes()'), false);
});

test('cook: refreshRecipes does not rebuild rows while search input is focused', async (t) => {
  const { win, doc, store } = await openCook(t);
  const q = doc.getElementById('q');
  q.focus();
  q.value = 'блин';
  q.dispatchEvent(new win.Event('input', { bubbles: true }));
  const rowsBefore = doc.querySelectorAll('#rows .card').length;
  store.recipes.push({ k: 'novyy', t: 'Новый суп', s: '2', tm: {}, tg: [], cu: 'Russian', i: [], st: ['шаг'] });
  await win.eval('refreshRecipes()');
  assert.equal(win.eval('R.length'), 3);
  assert.equal(doc.getElementById('q').value, 'блин');
  assert.equal(doc.querySelectorAll('#rows .card').length, rowsBefore);
  q.blur();
  q.dispatchEvent(new win.Event('input', { bubbles: true }));
  assert.equal(doc.querySelectorAll('#rows .card').length, 1);
});

test('cook: open recipe keeps pointing at the same dish after an insert', async (t) => {
  const { win, doc, store } = await openCook(t);
  win.eval('state.id = 1; state.screen = "recipe"; renderRecipe();');
  assert.equal(win.eval('R[state.id].k'), 'panir');
  store.recipes.unshift({ k: 'novyy', t: 'Новый суп', s: '2', tm: {}, tg: [], cu: 'Russian', i: [], st: ['шаг'] });
  await win.eval('refreshRecipes()');
  assert.equal(win.eval('state.id'), 2);
  assert.equal(win.eval('R[state.id].k'), 'panir');
  assert.ok(doc.body.textContent.includes('Панир'));
});

test('cook: match update refreshes MATCH via refreshRecipes', async (t) => {
  const { win, store } = await openCook(t);
  assert.equal(win.eval('MATCH.ts'), 'm1');
  store.match = { ts: 'm2', in_stock_products: 50, recipes: { panir: { h: 2, t: 3, p: 80 } } };
  await win.eval('refreshRecipes()');
  assert.equal(win.eval('MATCH.ts'), 'm2');
  await sleep(10);
});


const VAR_RECIPE = {
  k: 'pikanya', t: 'Пиканья целиком', s: '4', tm: { total: '100 min' }, tg: ['beef'], cu: 'Brazilian',
  i: [['пиканья', '1', 'kg', 0], ['соль', '2', 'tbsp', 0]],
  st: ['Базовый шаг один', 'Базовый шаг два'],
  variants: [{
    id: 'v-eyr-fraere', name: 'в эйр фраере',
    st: ['Фраер шаг один', 'Фраер шаг два', 'Фраер шаг три'],
    i: [['пиканья', '1', 'kg', 0], ['соль', '2', 'tbsp', 0], ['масло', '1', 'tsp', 0]],
    tm: { total: '25 min' },
  }],
};

test('cook: variants picker switches steps and ingredients, search matches variant name', async (t) => {
  const { win, doc } = await openCook(t, {
    recipes: [structuredClone(RECIPES[0]), structuredClone(VAR_RECIPE)],
    match: structuredClone(MATCH),
  });
  win.eval("state.q = 'фраер'; updateListRows();");
  assert.equal(doc.querySelectorAll('#rows .card').length, 1);
  assert.ok(doc.getElementById('rows').textContent.includes('Пиканья'));
  win.eval("state.q = ''; updateListRows();");
  win.eval("go('recipe', 1)");
  const chips = [...doc.querySelectorAll('#rcpVars .chip')].map((b) => b.textContent);
  assert.deepEqual(chips, ['Базовый', 'в эйр фраере']);
  assert.equal(doc.querySelector('#rcpVars .chip.on').textContent, 'Базовый');
  assert.equal(doc.querySelectorAll('.steplist li').length, 2);
  assert.equal(doc.querySelectorAll('#ings li').length, 2);
  doc.querySelectorAll('#rcpVars .chip')[1].click();
  assert.equal(win.eval('state.variant'), 'v-eyr-fraere');
  assert.equal(doc.querySelector('#rcpVars .chip.on').textContent, 'в эйр фраере');
  assert.equal(doc.querySelectorAll('.steplist li').length, 3);
  assert.ok(doc.querySelector('.steplist').textContent.includes('Фраер шаг один'));
  assert.equal(doc.querySelectorAll('#ings li').length, 3);
  const hidx = [...doc.querySelectorAll('h2')].findIndex((h) => h.textContent.startsWith('Шаги'));
  assert.ok(doc.querySelectorAll('h2')[hidx].textContent.includes('в эйр фраере'));
  // switching back to base restores base steps and ingredients
  doc.querySelectorAll('#rcpVars .chip')[0].click();
  assert.equal(win.eval('state.variant'), '');
  assert.equal(doc.querySelectorAll('.steplist li').length, 2);
  assert.equal(doc.querySelectorAll('#ings li').length, 2);
});

test('cook: variant picker appears in the pre-cook card and drives the cooking session', async (t) => {
  const { win, doc } = await openCook(t, {
    recipes: [structuredClone(VAR_RECIPE)],
    match: { ts: 'm1', in_stock_products: 0, recipes: {} },
  });
  win.eval("go('recipe', 0)");
  doc.getElementById('startCook').click();
  assert.ok(doc.getElementById('precook').classList.contains('on'));
  assert.equal(doc.getElementById('pcVar').hidden, false);
  assert.deepEqual([...doc.querySelectorAll('#pcVarChips .chip')].map((b) => b.textContent), ['Базовый', 'в эйр фраере']);
  assert.equal(doc.getElementById('cook').classList.contains('on'), false);
  doc.querySelectorAll('#pcVarChips .chip')[1].click();
  assert.equal(win.eval('state.variant'), 'v-eyr-fraere');
  assert.equal(doc.querySelectorAll('#pcIng li').length, 3);
  doc.getElementById('pcGo').click();
  assert.equal(doc.getElementById('cook').classList.contains('on'), true);
  assert.equal(doc.getElementById('cookPos').textContent, '1 / 3');
  assert.ok(doc.getElementById('cookTitle').textContent.includes('в эйр фраере'));
  assert.ok(doc.getElementById('cookText').textContent.includes('Фраер шаг один'));
  const sess = JSON.parse(win.localStorage.getItem('kw_cook_session'));
  assert.equal(sess.variantId, 'v-eyr-fraere');
  assert.equal(sess.variant, 'в эйр фраере');
  assert.equal(sess.total, 3);
  // the journal / cook log records the variation
  win.eval('openCookLog()');
  assert.ok(doc.getElementById('clSum').textContent.includes('в эйр фраере'));
  assert.ok(doc.getElementById('clSum').textContent.includes('все 3 шагов'));
  win.eval('saveCookLog(false)');
  const logs = JSON.parse(win.localStorage.getItem('kw_cook_log'));
  assert.equal(logs[logs.length - 1].variant, 'в эйр фраере');
  assert.equal(logs[logs.length - 1].steps, 3);
  assert.equal(doc.getElementById('cook').classList.contains('on'), false);
});

test('cook: ?cook=1 on a variant recipe opens the picker; &resume=1&var= resumes cooking directly', async (t) => {
  const routes = () => ({
    'recipes.json': () => [structuredClone(VAR_RECIPE)],
    'match.json': () => ({}),
    'cook_timers.json': {}, 'last_add.json': {}, 'cook_state.json': {}, 'cook_cmd.json': {}, 'vision.json': {},
    'cooking.json': {},
  });
  const first = await loadPage('cook.html', {
    routes: routes(),
    url: 'https://kitchen.test/kitchen/cook.html?cook=1#pikanya',
  });
  t.after(() => first.dom.window.close());
  assert.equal(first.win.eval("document.getElementById('precook').classList.contains('on')"), true);
  assert.equal(first.win.eval("document.getElementById('cook').classList.contains('on')"), false);
  assert.equal(first.win.eval('state.variant'), '');

  const second = await loadPage('cook.html', {
    routes: routes(),
    url: 'https://kitchen.test/kitchen/cook.html?cook=1&resume=1&var=v-eyr-fraere#pikanya',
  });
  t.after(() => second.dom.window.close());
  assert.equal(second.win.eval("document.getElementById('cook').classList.contains('on')"), true);
  assert.equal(second.doc.getElementById('cookPos').textContent, '1 / 3');
  assert.ok(second.doc.getElementById('cookTitle').textContent.includes('в эйр фраере'));
});


test('cook: search tokenizes the query and ranks variant-name matches first', async (t) => {
  const { win, doc } = await openCook(t, {
    recipes: [structuredClone(VAR_RECIPE), structuredClone(RECIPES[0])],
    match: structuredClone(MATCH),
  });
  win.eval("state.q = 'в фраере'; updateListRows();");
  const rows = [...doc.querySelectorAll('#rows .card')].map((c) => c.textContent);
  assert.equal(rows.length, 1);
  assert.ok(rows[0].includes('Пиканья'));
  win.eval("state.q = 'фраер'; updateListRows();");
  assert.equal(doc.querySelectorAll('#rows .card').length, 1);
  // when another recipe title also mentions the appliance, the variant match still comes first
  const extra = { k: 'airfryer-chicken', t: 'Куриные ножки в эир фраере', s: '2', tm: {}, tg: ['airfryer'], cu: '',
    i: [['курица', '1', 'kg', 0]], st: ['шаг 1'] };
  win.eval(`R.unshift(${JSON.stringify(extra)}); state.q = 'фраере'; updateListRows();`);
  const rows2 = [...doc.querySelectorAll('#rows .card')].map((c) => c.textContent);
  assert.equal(rows2.length, 2);
  assert.ok(rows2[0].includes('Пиканья'), 'variant match outranks the competitor listed before it: ' + rows2[0].slice(0, 40));
  win.eval("state.q = 'в фраере'; updateListRows();");
  assert.equal(doc.querySelectorAll('#rows .card').length, 2);
  assert.ok(doc.querySelector('#rows .card').textContent.includes('Пиканья'));
  win.eval("state.q = 'пиканья в эйр фраере'; updateListRows();");
  assert.equal(doc.querySelectorAll('#rows .card').length, 1);
  assert.ok(doc.querySelector('#rows .card').textContent.includes('Пиканья'));
});


test('cook: refreshRecipes revalidates with ETag and skips work on 304', async (t) => {
  const { win, doc } = await openCook(t, {
    recipes: structuredClone(RECIPES),
    match: structuredClone(MATCH),
  });
  win.eval(`COOK_ETAG.recipes = '"r1"'; COOK_ETAG.match = '"m1"';`);
  const calls = [];
  win.fetch = (url, init) => {
    calls.push({ url: String(url), h: (init && init.headers) || {} });
    return Promise.resolve({ status: 304, ok: false, headers: { get: () => null }, json: async () => { throw new Error('no parse on 304'); } });
  };
  const changed = await win.eval('refreshRecipes()');
  assert.equal(changed, false);
  assert.equal(calls.length, 2);
  assert.equal(calls[0].h['If-None-Match'], '"r1"');
  assert.equal(calls[1].h['If-None-Match'], '"m1"');
  // hidden document -> no polling request
  calls.length = 0;
  Object.defineProperty(doc, 'hidden', { value: true, configurable: true });
  const hiddenRes = await win.eval('refreshRecipes()');
  assert.equal(hiddenRes, false);
  assert.equal(calls.length, 0);
});


test('cook: cards hide tags, show one stock indicator and empty state actions', async (t) => {
  const { win, doc } = await openCook(t);
  const first = doc.querySelector('#rows .card');
  assert.ok(first.querySelector('.m'));
  assert.ok(!first.querySelector('.m').textContent.includes('russian'));
  const badge = doc.querySelector('#rows .mbadge');
  assert.ok(badge && badge.querySelector('i'));
  const q = doc.getElementById('q');
  q.value = 'нетакого';
  q.dispatchEvent(new win.Event('input', { bubbles: true }));
  assert.ok(doc.getElementById('emptyResetFlt'));
  assert.ok(doc.getElementById('emptyClearQ'));
});
