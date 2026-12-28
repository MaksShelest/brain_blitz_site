"""Offline publication checks. Exit 1 for an incomplete or review-only site."""
import re
import sys
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote

from price import ROOT, PAGES, check_catalog

NOINDEX = ('offer.html', 'contacts.html', 'contacts-en.html')
REQUIRED = (*PAGES, 'privacy.html', *NOINDEX)
MARKERS = {
    'устаревшее условие Premium': r'ежедневн|полноч|полуноч|каждый день|раз в день|подсказк\w* в день|\b(?:daily|midnight|every day|per day|once a day)\b',
    'незаполненное поле': r'\[(?:фио|инн|дата[^\]]*|указать[^\]]*|вставить[^\]]*)\]|\[placeholder\]|_{3,}|\{\{[^}]+\}\}|\b(?:TODO|TBD|FIXME|XXX)\b',
    'черновик': r'чернов|проект (?:для проверки|оферт|политик)|проект</title>|draft\b|требу[ею]т подтверждения|ещё не опубликована|not been published yet',
    'тестовый адрес': r'(?:https?:)?//(?:[^\s/"\']*[.\-])?(?:dev\d*|test|staging|sandbox|localhost|127\.0\.0\.1|0\.0\.0\.0)\b|(?:https?://|href=["\']|src=["\'])[^\s"\']*[/._-]dev(?:[/._:-]|\b)',
}


class RobotsMeta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_head = False
        self.directives = []

    def handle_starttag(self, tag, attrs):
        if tag == 'head':
            self.in_head = True
        attributes = dict(attrs)
        if self.in_head and tag == 'meta' and attributes.get('name', '').lower() == 'robots':
            self.directives.append(attributes.get('content', '').strip().lower())

    def handle_endtag(self, tag):
        if tag == 'head':
            self.in_head = False


def check_page(file, source):
    meta = RobotsMeta()
    meta.feed(source)
    if file.name in NOINDEX:
        if meta.directives != ['noindex, follow']:
            yield f'{file.name} — нужна одна директива noindex, follow в head'
    elif any(re.search(r'\b(noindex|none)\b', value) for value in meta.directives):
        yield f'{file.name} — индексация отключена'
    if file.name in ('index.html', 'en.html'):
        if re.search(r'@|mailto:|\b(ИНН|НПД|NPD|self-employed|самозанят\w*)\b', source, re.I):
            yield f'{file.name} — на главной остались контактные данные или статус продавца'


def check(root):
    for name in REQUIRED:
        if not (root / name).is_file():
            yield f'{name} отсутствует'
    try:
        check_catalog(root)
    except (OSError, ValueError) as error:
        yield str(error)
    # Compare against the public offer without storing personal details in this tool.
    offer = root / 'offer.html'
    seller = None
    if offer.is_file():
        seller = re.search(r'id="section-8".*?<p>([^<]+)<br>.*?ИНН (\d{12})\b',
                           offer.read_text(encoding='utf-8'), re.S)
        if not seller:
            yield 'offer.html — проверьте реквизиты в разделе 8'
    for file in sorted(root.rglob('*')):
        if file.suffix.lower() not in {'.js', '.css', '.html', '.json', '.svg'}:
            continue
        if any(part.startswith('.') for part in file.relative_to(root).parts):
            continue
        source = file.read_text(encoding='utf-8')
        text = unquote(unescape(source))
        if file.suffix == '.html':
            yield from check_page(file, source)
        if seller:
            expected = int(file.name in NOINDEX)
            if any(text.count(value) != expected for value in seller.groups()):
                yield f'{file.name} — проверьте размещение реквизитов продавца'
        for label, pattern in MARKERS.items():
            match = re.search(pattern, text, re.I)
            if match:
                line = text.count('\n', 0, match.start()) + 1
                yield f'{file.name}:{line} — {label}'
        if file.name in PAGES:
            for doc in ('offer.html', 'privacy.html'):
                if text.count(f'href="./{doc}"') < 2:
                    yield f'{file.name} — нужны прямые ссылки на {doc} из блока и подвала'
        if file.name == 'offer.html':
            plain = ' '.join(re.sub('<[^>]+>', '', text).split())
            if not re.search(r'ИНН\s*\d{12}\b', plain):
                yield 'offer.html — проверьте ИНН плательщика НПД'
            if 'href="./premium.html#offers"' not in source or 'Редакция ' not in plain:
                yield 'offer.html — проверьте ссылку на предложения и редакцию оферты'


if __name__ == '__main__':
    folder = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    errors = list(check(folder))
    if errors:
        print('Выпуск заблокирован', *errors, sep='\n')
        sys.exit(1)
    print('Автопроверка пройдена. Нужны ручная сверка production и согласование владельца.')
