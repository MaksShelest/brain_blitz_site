'use strict';
(() => {
  // Set once to the HTTPS URL of the public production object. Empty = offline.
  const CATALOG_URL = "";
  const MAX_BYTES = 32 * 1024;
  const REFRESH_MS = 300_000;
  const TIMEOUT_MS = 10_000;
  const status = document.getElementById('catalog-status');
  const note = document.getElementById('catalog-note');
  const list = document.getElementById('catalog-products');
  const en = document.documentElement.lang === 'en';
  const t = (ru, english) => en ? english : ru;
  const unavailable = t('Покупки пока недоступны', 'Purchases are not yet available');
  const fallback = t('Актуальные условия смотрите в игре.', 'Check the game for current offers.');

  function clearOffers(message) {
    list.replaceChildren();
    status.textContent = message;
    note.textContent = message;
  }

  if (!CATALOG_URL) {
    clearOffers(unavailable);
    return;
  }
  if (!/^https:\/\/storage\.yandexcloud\.net\/skray-bb-site-prod-[a-z0-9]{6,40}\/brain-blitz\/catalog\.json$/.test(CATALOG_URL)) {
    clearOffers(fallback);
    return;
  }

  clearOffers(fallback);

  function requireValid(condition) {
    if (!condition) throw new Error('Invalid public catalog');
  }

  function integer(value, min, max) {
    return Number.isInteger(value) && value >= min && value <= max;
  }

  function utc(value) {
    requireValid(typeof value === 'string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(value));
    const time = Date.parse(value);
    requireValid(Number.isFinite(time) && new Date(time).toISOString() === value.slice(0, -1) + '.000Z');
    return time;
  }

  function validate(data) {
    requireValid(data && data.schema_version === 1 && data.game === 'brain_blitz' && data.currency === 'RUB');
    requireValid(typeof data.revision === 'string' && /^[a-f0-9]{32}$/.test(data.revision));
    const generated = utc(data.generated_at);
    const expires = data.valid_until === null ? null : utc(data.valid_until);
    const items = data.products;
    requireValid(typeof data.sales_enabled === 'boolean' && Array.isArray(items) && items.length <= 49);
    requireValid(data.sales_enabled || (!items.length && expires === null));
    const ids = new Set();
    let packs = 0;
    let sale = false;
    for (const item of items) {
      requireValid(item && typeof item.product_id === 'string' && !ids.has(item.product_id));
      ids.add(item.product_id);
      requireValid(integer(item.price_minor, 1, 100_000_000) && integer(item.sort_order, 0, 9999));
      if (item.type === 'premium') {
        requireValid(item.product_id === 'premium_lifetime' && item.sort_order === 0);
        requireValid(item.intro_bonus_hints === 10 && !('quantity' in item));
        sale = 'base_minor' in item;
        if (sale) requireValid(integer(item.base_minor, item.price_minor + 1, 100_000_000));
      } else {
        requireValid(item.type === 'hints' && /^hints_[1-9][0-9]{0,15}$/.test(item.product_id));
        requireValid(!('base_minor' in item) && !('intro_bonus_hints' in item));
        requireValid(integer(item.quantity, 1, 10_000) && ++packs <= 48);
      }
    }
    requireValid(sale ? expires !== null && expires > generated : expires === null);
    items.sort((a, b) => a.sort_order - b.sort_order || (a.product_id < b.product_id ? -1 : 1));
    return { enabled: data.sales_enabled, items, expires };
  }

  async function readCatalog(signal) {
    const response = await fetch(CATALOG_URL, {
      credentials: 'omit', referrerPolicy: 'no-referrer', redirect: 'error', signal
    });
    requireValid(response.status === 200 && response.body);
    requireValid(Number(response.headers.get('Content-Length')) <= MAX_BYTES);
    // Bound the decoded body too, even for compressed responses without a length.
    const reader = response.body.getReader();
    const bytes = new Uint8Array(MAX_BYTES);
    let offset = 0;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      requireValid(offset + value.length <= MAX_BYTES);
      bytes.set(value, offset);
      offset += value.length;
    }
    // Preserve a BOM so JSON.parse rejects it, as required by v1.
    const text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes.subarray(0, offset));
    return validate(JSON.parse(text));
  }

  const money = new Intl.NumberFormat(t('ru-RU', 'en-US'), {
    style: 'currency', currency: 'RUB', currencyDisplay: 'narrowSymbol'
  });
  const plurals = new Intl.PluralRules(t('ru', 'en'));
  function hints(n) {
    const forms = en ? {one: 'hint', other: 'hints'} : {one: 'подсказка', few: 'подсказки', many: 'подсказок'};
    return n + ' ' + forms[plurals.select(n)];
  }

  function append(parent, tag, content) {
    const node = document.createElement(tag);
    node.textContent = content;
    parent.append(node);
    return node;
  }

  function render(catalog) {
    if (!catalog.enabled) return clearOffers(t('Продажи отключены', 'Sales are disabled'));
    if (!catalog.items.length) return clearOffers(t('Сейчас нет доступных товаров', 'No products are currently available'));
    const rows = document.createDocumentFragment();
    for (const item of catalog.items) {
      const row = document.createElement('li');
      const premium = item.type === 'premium';
      const label = append(row, 'div', premium ? 'Brain Blitz Premium' : hints(item.quantity));
      if (premium) {
        const n = item.intro_bonus_hints;
        append(label, 'small', t(
          'При первой покупке Premium возможен бонус до ' + n + ' подсказок. Доступность и итоговые условия проверьте в игре.',
          'Your first Premium purchase may include up to ' + n + ' bonus hints. Check eligibility and final terms in the game.'
        ));
      }
      const prices = document.createElement('div');
      if (premium && item.base_minor) {
        const base = append(prices, 's', money.format(item.base_minor / 100));
        base.setAttribute('aria-label', t('Обычная цена ', 'Regular price ') + base.textContent);
      }
      append(prices, 'span', money.format(item.price_minor / 100));
      row.append(prices);
      rows.append(row);
    }
    if (catalog.expires !== null) requireValid(Date.now() < catalog.expires);
    list.replaceChildren(rows);
    note.textContent = t('Проверь в игре, какие предложения доступны твоему аккаунту.',
                         'Check the game to see which offers are available for your account.');
    status.textContent = t('Цены в рублях. Доступность и итоговые условия проверь в игре.',
                           'Prices in Russian rubles. Check availability and final terms in the game.');
  }

  let deadline = null;
  let nextPoll = 0;
  let timer;
  let active;
  let suspended = false;

  function schedule() {
    clearTimeout(timer);
    if (document.hidden || suspended) return;
    const wakeAt = Math.min(active ? Infinity : nextPoll, deadline ?? Infinity);
    if (Number.isFinite(wakeAt)) timer = setTimeout(check, Math.max(0, wakeAt - Date.now()));
  }

  function check() {
    if (document.hidden || suspended) return;
    const now = Date.now();
    const expired = deadline !== null && now >= deadline;
    if (expired) {
      deadline = null;
      clearOffers(fallback);
    }
    if (expired || (!active && now >= nextPoll)) refresh();
    else schedule();
  }

  async function refresh() {
    active?.abort();
    const request = new AbortController();
    active = request;
    nextPoll = Date.now() + REFRESH_MS;
    schedule(); // The previous discount may expire while this fetch is pending.
    const timeout = setTimeout(() => request.abort(), TIMEOUT_MS);
    try {
      const catalog = await readCatalog(request.signal);
      if (active !== request) return;
      requireValid(!request.signal.aborted);
      render(catalog);
      deadline = catalog.expires;
    } catch {
      request.abort();
      if (active !== request) return;
      deadline = null;
      // An expired cached snapshot must not trigger an immediate retry loop.
      clearOffers(fallback);
    } finally {
      clearTimeout(timeout);
      if (active === request) {
        active = null;
        schedule();
      }
    }
  }

  document.addEventListener('visibilitychange', () => document.hidden ? clearTimeout(timer) : check());
  window.addEventListener('pagehide', () => {
    suspended = true;
    clearTimeout(timer);
    if (active) {
      active.abort();
      active = null;
      nextPoll = 0;
    }
  });
  window.addEventListener('pageshow', () => {
    suspended = false;
    check();
  });
  check();
})();
