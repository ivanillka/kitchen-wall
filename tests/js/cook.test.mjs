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
