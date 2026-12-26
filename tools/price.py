"""Refresh and verify the static bilingual price, including the no-JS version."""
import argparse
import re
from pathlib import Path

# Preview only. Confirm against the production public offer before enabling sales.
PRICE_KOPECKS = 6900
PAGES = ('index.html', 'en.html', 'premium.html', 'premium-en.html')
ROOT = Path(__file__).resolve().parents[1]


def formatted():
    rub, kop = divmod(PRICE_KOPECKS, 100)
    return (f'{rub},{kop:02}' if kop else str(rub)) + ' ₽'


def refresh(folder, write=False):
    for name in PAGES:
        file = folder / name
        original = file.read_text(encoding='utf-8')
        updated, count = re.subn(r'(<span data-price>)[^<]*(</span>)',
                                 lambda m: m[1] + formatted() + m[2], original)
        if count != 1:
            raise ValueError(f'{name}: expected one data-price')
        if write:
            file.write_text(updated, encoding='utf-8')
        elif updated != original:
            raise ValueError(f'{name}: stale price')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--write', action='store_true')
    refresh(ROOT, parser.parse_args().write)
