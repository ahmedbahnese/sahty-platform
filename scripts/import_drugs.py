#!/usr/bin/env python3
"""استيراد مرة واحدة قابل إعادة: CC0 CSV دفعات 500 بلا استبدال قائم.
التشغيل ببيئة DATABASE_URL إنتاجية بيد مشغّل موثوق:
  python scripts/import_drugs.py [--csv path]
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--csv')
    args = parser.parse_args()
    from main import app
    with app.app_context():
        from src.services.drug_dictionary import fetch_and_import, import_drugs
        if args.csv:
            with open(args.csv, encoding='utf-8') as fh:
                result = import_drugs(csv.DictReader(fh))
        else:
            result = fetch_and_import()
        print(result)


if __name__ == '__main__':
    main()
