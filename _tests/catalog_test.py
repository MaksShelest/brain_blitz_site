"""Offline Playwright tests. Fulfil every browser request in memory."""
import json
import os
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SITE = 'https://example.invalid/brain_blitz_site/'
OBJECT = 'https://storage.yandexcloud.net/skray-bb-site-prod-' + 'abcdef/brain-blitz/catalog.json'
START = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
DISABLED = json.loads((HERE / 'disabled.json').read_text())
SALE = json.loads((HERE / 'sale.json').read_text())
EMPTY = dict(DISABLED, sales_enabled=True)
PACK, PREMIUM, SMALL = SALE['products']
REGULAR = dict(PREMIUM, price_minor=7295)
del REGULAR['base_minor']
SINGLE = dict(EMPTY, products=[REGULAR])
FALLBACK = 'Актуальные условия смотрите в игре.'


class Site:
    def __init__(self, browser, enabled=True, js=True):
        self.payload = DISABLED
        self.requests = []
        self.pending = []
        self.errors = []
        self.url = OBJECT if enabled else ''
        self.page = browser.new_page(java_script_enabled=js, reduced_motion='reduce')
        self.page.route('**/*', self.route)
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))
        if js:
            self.page.clock.install(time=START)
        self.status = self.page.locator('#catalog-status')
        self.rows = self.page.locator('#catalog-products li')

    def route(self, route):
        url = route.request.url
        if url.startswith(SITE):
            path = ROOT / urlsplit(url[len(SITE):]).path
            if path.name == 'catalog.js':
                source = re.sub(r'const CATALOG_URL = "[^"]*";',
                                f'const CATALOG_URL = "{self.url}";', path.read_text())
                route.fulfill(body=source, content_type='text/javascript')
            else:
                route.fulfill(path=path)
            return
        if url != OBJECT:
            self.errors.append(url)
            route.abort()
            return
        self.requests.append(route.request)
        if self.payload == 'network':
            route.abort()
        elif self.payload == 'hold':
            self.pending.append(route)
        else:
            body = self.payload
            if isinstance(body, dict):
                body = json.dumps(body)
            route.fulfill(status=503 if body == 'http' else 200, body=json.dumps(SINGLE) if body == 'cors' else body,
                          headers={'Access-Control-Allow-Origin': (
                              'https://other.invalid' if body == 'cors' else '*')},
                          content_type='application/json')

    def open(self, payload, en=False):
        self.payload = payload
        self.page.goto(SITE + ('premium-en.html' if en else 'premium.html'))

    def hidden(self, value):
        self.page.evaluate("""value => {
          Object.defineProperty(document,'hidden',{value,configurable:true});
          document.dispatchEvent(new Event('visibilitychange'));
        }""", value)

    def verify(self):
        for req in self.requests:
            assert req.method == 'GET'
            assert not {'cookie', 'authorization', 'referer'} & req.all_headers().keys()
        assert not self.errors, self.errors
        self.page.close()


def basic(browser):
    for js in (False, True):
        s = Site(browser, enabled=not js, js=js)
        for en in (False, True):
            s.open(SALE, en)
            expect(s.rows).to_have_count(0)
            expect(s.status).to_contain_text('Purchases' if en else 'Покупки пока недоступны')
        assert not s.requests
        s.verify()
    s = Site(browser)
    for en in (False, True):
        for payload, ru, eng in [(DISABLED, 'Продажи отключены', 'Sales are disabled'),
                                 (EMPTY, 'Сейчас нет доступных товаров', 'No products are currently available')]:
            s.open(payload, en)
            expect(s.status).to_have_text(eng if en else ru)
            expect(s.rows).to_have_count(0)
        s.open(SINGLE, en)
        expect(s.rows).to_have_count(1)
        expect(s.rows.first).to_contain_text('72.95' if en else '72,95')
        s.open(SALE, en)
        expect(s.rows).to_have_count(3)
        expect(s.rows.first.locator('s')).to_contain_text('71.00' if en else '71,00')
        expect(s.rows.first.locator('span')).to_contain_text('60.50' if en else '60,50')
        expect(s.rows.nth(1)).to_contain_text('2 hints' if en else '2 подсказки')
        expect(s.rows.last).to_contain_text('21 hints' if en else '21 подсказка')
        assert '₽' in s.rows.first.inner_text()
        assert not s.rows.locator('a,button,form').count()
        for width in (320, 390, 768, 1366):
            s.page.set_viewport_size(dict(width=width, height=800))
            assert s.page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert len(s.requests) == 8
    packs = [dict(PACK, product_id=f'hints_{i}', quantity=10000, price_minor=100000000)
             for i in range(1, 49)]
    s.page.set_viewport_size(dict(width=320, height=700))
    s.open(dict(EMPTY, products=packs))
    expect(s.rows).to_have_count(48)
    assert s.page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    s.open(dict(EMPTY, products=[REGULAR, *packs]))
    expect(s.rows).to_have_count(49)
    s.payload = dict(EMPTY, products=[*packs, dict(PACK, product_id='hints_49')])
    s.page.clock.fast_forward(300001)
    expect(s.rows).to_have_count(0)
    expect(s.status).to_have_text(FALLBACK)
    s.verify()
    print('OK offline, no JS, disabled, empty, Premium, packs, sale, RU/EN, max sizes')


def errors(browser):
    s = Site(browser)
    invalid = ['network', 'http', 'cors', '{', b'\xff', '\ufeff'+json.dumps(SINGLE),
               json.dumps(SINGLE).ljust(32769), dict(SINGLE, schema_version=2),
               dict(SINGLE, currency='USD'), dict(SINGLE, game='x'), dict(SINGLE, revision='?'),
               dict(SINGLE, sales_enabled=1), dict(SINGLE, sales_enabled=False),
               dict(SINGLE, products=[PACK, PACK]), dict(SALE, valid_until=None),
               dict(SALE, valid_until='2026-02-31T12:00:00Z'),
               dict(SALE, valid_until=SALE['generated_at']), dict(SINGLE, valid_until=SALE['valid_until'])]
    for item in [dict(PACK, quantity=0), dict(PACK, quantity=True), dict(PACK, quantity=10001),
                 dict(PACK, sort_order=10000), dict(PACK, product_id='<img src=x>'),
                 dict(REGULAR, intro_bonus_hints=11), dict(REGULAR, price_minor=100000001),
                 dict(REGULAR, price_minor=0), dict(REGULAR, price_minor='99'),
                 dict(REGULAR, price_minor=1.5), dict(PACK, type='unsupported')]:
        invalid.append(dict(EMPTY, products=[item]))
    s.open(SINGLE)
    for index, payload in enumerate(invalid):
        if index:
            s.payload = SINGLE
            s.page.clock.fast_forward(300001)
        expect(s.rows).to_have_count(1)
        s.payload = payload
        s.page.clock.fast_forward(300001)
        expect(s.status).to_have_text(FALLBACK)
        expect(s.rows).to_have_count(0)
    assert len(s.requests) == 2 * len(invalid)
    s.verify()
    print('OK cleared previous prices after', len(invalid), 'network/format/contract errors')


def timing(browser):
    s = Site(browser)
    s.open(SALE)
    expect(s.rows).to_have_count(3)
    s.page.clock.fast_forward(31000)
    expect(s.rows).to_have_count(0)
    expect(s.status).to_have_text(FALLBACK)
    s.page.wait_for_timeout(100)
    assert len(s.requests) == 2
    s.page.clock.fast_forward(280000)
    assert len(s.requests) == 2
    s.payload = SINGLE
    s.page.clock.fast_forward(21000)
    expect(s.rows).to_have_count(1)
    s.hidden(True)
    s.page.clock.fast_forward(610000)
    assert len(s.requests) == 3
    s.payload = 'hold'
    s.hidden(False)
    s.page.wait_for_timeout(100)
    assert len(s.pending) == 1
    s.page.clock.fast_forward(10001)
    expect(s.rows).to_have_count(0)
    expect(s.status).to_have_text(FALLBACK)
    s.pending.pop().abort()  # Release the intercepted route after the client timed out.
    s.verify()

    s = Site(browser)
    s.open(SALE)
    expect(s.rows).to_have_count(3)
    s.hidden(True)
    s.page.clock.fast_forward(31000)
    assert len(s.requests) == 1
    s.payload = SINGLE
    s.hidden(False)
    expect(s.rows).to_have_count(1)
    assert len(s.requests) == 2
    s.verify()
    print('OK expiry, stale cache, changed price, visibility, polling, timeout')


def late_response(browser):
    s = Site(browser)
    # Simulate a fetch that ignores cancellation while the page is in the back-forward cache.
    s.page.add_init_script("""
        const realFetch = window.fetch;
        window.fetch = (...args) => {
          window.fetch = realFetch;
          return new Promise(resolve => {
            window.finishOld = data => resolve(new Response(JSON.stringify(data)));
          });
        };
    """)
    s.open(SINGLE)
    s.page.evaluate("""() => {
        window.dispatchEvent(new Event('pagehide'));
        window.dispatchEvent(new Event('pageshow'));
    }""")
    expect(s.rows).to_have_count(1)
    s.page.evaluate('old => window.finishOld(old)', DISABLED)
    s.page.wait_for_timeout(50)
    expect(s.rows).to_have_count(1)
    s.verify()
    print('OK late response after page restoration ignored')


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM') or shutil.which('chromium'))
        basic(browser)
        errors(browser)
        timing(browser)
        late_response(browser)
        browser.close()
