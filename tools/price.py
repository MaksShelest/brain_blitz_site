"""Check the public catalog setup offline. Never write prices into pages."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREMIUM = ('premium.html', 'premium-en.html')
PAGES = ('index.html', 'en.html', *PREMIUM)
PUBLIC_OBJECT = re.compile(
    r'https://storage\.yandexcloud\.net/skray-bb-site-prod-[a-z0-9]{6,40}/brain-blitz/catalog\.json'
)


def check_catalog(folder):
    script = (folder / 'catalog.js').read_text(encoding='utf-8')
    urls = re.findall(r'^\s*const CATALOG_URL = "([^"]*)";$', script, re.M)
    if len(urls) != 1 or (urls[0] and not PUBLIC_OBJECT.fullmatch(urls[0])):
        raise ValueError('catalog.js — нужен пустой CATALOG_URL или публичный HTTPS-адрес объекта PROD')
    for file in folder.glob('*.html'):
        source = file.read_text(encoding='utf-8')
        if re.search(r'data-price|₽|\d\s*(?:руб|RUB\b)|(?:RUB\s*)\d', source, re.I):
            raise ValueError(f'{file.name} — статическая цена')
        if source.count('./catalog.js') != int(file.name in PREMIUM):
            raise ValueError(f'{file.name} — проверьте подключение каталога')
        if file.name in PREMIUM:
            status = 'Покупки пока недоступны' if file.name == 'premium.html' else 'Purchases are not available'
            for marker in ('id="offers"', 'id="catalog-status"', '<ul id="catalog-products"></ul>', status):
                if source.count(marker) != 1:
                    raise ValueError(f'{file.name} — проверьте {marker}')
    return bool(urls[0])


if __name__ == '__main__':
    print('URL каталога задан.' if check_catalog(ROOT) else 'Каталог отключён. Статических цен нет.')
