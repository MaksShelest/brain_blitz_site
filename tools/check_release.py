"""Offline publication checks. Exit 1 for an incomplete or review-only site."""
import re
import sys
from html import unescape
from pathlib import Path
from urllib.parse import unquote

from price import ROOT, PAGES, refresh, formatted

REQUIRED = (*PAGES, 'offer.html', 'privacy.html')
MARKERS = {
    'незаполненное поле': r'\[(?:фио|инн|дата[^\]]*|указать[^\]]*|вставить[^\]]*)\]|\[placeholder\]|_{3,}|\{\{[^}]+\}\}|\b(?:TODO|TBD|FIXME|XXX)\b',
    'черновик': r'чернов|проект (?:для проверки|оферт|политик)|проект</title>|draft\b|noindex|требу[ею]т подтверждения|ещё не опубликована|not been published yet',
    'тестовый адрес': r'(?:https?:)?//(?:[^\s/"\']*[.\-])?(?:dev\d*|test|staging|sandbox|localhost|127\.0\.0\.1|0\.0\.0\.0)\b|(?:https?://|href=["\']|src=["\'])[^\s"\']*[/._-]dev(?:[/._:-]|\b)',
}


def check(root):
    for name in REQUIRED:
        if not (root / name).is_file():
            yield f'{name} отсутствует'
    try:
        refresh(root)
    except (OSError, ValueError) as error:
        yield str(error)
    for file in sorted(root.rglob('*')):
        if file.suffix.lower() not in {'.js', '.css', '.html', '.json', '.svg'}:
            continue
        if any(part.startswith('.') for part in file.relative_to(root).parts):
            continue
        text = unquote(unescape(file.read_text(encoding='utf-8')))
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
            if f'Стартовая цена Premium — {formatted()}' not in plain:
                yield 'offer.html — сверьте стартовую цену и версию оферты'


if __name__ == '__main__':
    folder = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT
    errors = list(check(folder))
    if errors:
        print('Выпуск заблокирован', *errors, sep='\n')
        sys.exit(1)
    print('Автопроверка пройдена. Нужны ручная сверка production и согласование владельца.')
