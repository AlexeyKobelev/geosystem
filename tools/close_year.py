"""Закрыть год после проверки охвата, сопоставимости и качества данных."""

import argparse

from server import catalog

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("year", type=int)
    p.add_argument("--confirm-sha256")
    p.add_argument("--review-note")
    args = p.parse_args()
    catalog.init()
    with catalog.connection() as db:
        print(catalog.closure_stats(db, args.year))
    if args.confirm_sha256:
        catalog.seal(args.year, args.confirm_sha256, args.review_note or "")
        print("Год закрыт. Изменения этого раздела каталога заблокированы.")
