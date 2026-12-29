"""Builds the daily car puzzles from tools/car_items.csv.

    py tools/build_car.py [--today YYYY-MM-DD] [--root PATH]

Pictures are expected in img/car/. Days up to today's are never changed.
"""

import re
import sys
from urllib.parse import quote, unquote

import daily

SEED = 20261230
MINIMUM = 20
COLUMNS = ("id", "kind", "make", "model", "trim", "engine", "year", "km",
           "price", "photo_file", "photo_author", "photo_licence")
LABELS = {"new": "Cena po ceniku", "used": "Cena v oglasu"}
FILE_PAGE = "https://commons.wikimedia.org/wiki/"
# Digits, optionally grouped by Slovenian thousands dots.
WHOLE = re.compile(r"[0-9]+|[0-9]{1,3}(\.[0-9]{3})+")


def whole(text):
    """A whole number of at least 0, or None."""
    text = text.strip()
    return int(text.replace(".", "")) if WHOLE.fullmatch(text) else None


def price_of(row):
    return whole(row.get("price", "").strip().strip("€")) or None


def file_name(text):
    """The Commons file name without its "File:" prefix, not percent-encoded.

    None for a web address.
    """
    name = unquote(text).strip()
    if "://" in name:
        return None
    if name.lower().startswith("file:"):
        name = name[len("file:"):].strip()
    return name


def problem(row):
    """Why the row cannot be a puzzle, or None."""
    if row.get("kind") not in LABELS:
        return "unknown kind"
    if price_of(row) is None:
        return "no usable price"
    needed = ["make", "model", "photo_file", "photo_author", "photo_licence"]
    for name in needed:
        if not row.get(name):
            return f"no {name}"
    name = file_name(row["photo_file"])
    if name is None:
        return "photo_file is a web address, not a file name"
    if not name:
        return "no photo_file"
    if row["kind"] == "used":
        if not whole(row.get("year", "")):
            return "no usable year"
        if whole(row.get("km", "")) is None:
            return "no usable km"
    return None


def car_puzzle(row):
    if problem(row):
        return None
    if row["kind"] == "new":
        bits = ["nov", row.get("trim"), row.get("engine")]
    else:
        km = f"{whole(row['km']):,}".replace(",", ".")
        bits = ["rabljen", str(whole(row["year"])), f"{km} km",
                row.get("engine")]
    title = "File:" + file_name(row["photo_file"])
    return {
        "title": f"{row['make']} {row['model']}",
        "sub": " · ".join(filter(None, bits)),
        "answer": price_of(row), "decimals": 0, "label": LABELS[row["kind"]],
        "img": f"img/car/{row['id']}.jpg",
        "credit": f"Foto: {row['photo_author']}, {row['photo_licence']}, "
                  "Wikimedia Commons (pomanjšano)",
        "creditUrl": FILE_PAGE + quote(title.replace(" ", "_"), safe=":"),
    }


def main(argv=None):
    args = daily.arguments(__doc__.splitlines()[0], argv)

    def build(row):
        puzzle = car_puzzle(row)
        if not puzzle:
            return None, problem(row)
        path = args.root / puzzle["img"]
        if not path.is_file():
            return None, "no picture"
        if not daily.is_jpeg(path):
            return None, "picture is not a JPEG"
        return puzzle, None

    rows = daily.read_rows(args.root / "tools" / "car_items.csv",
                           COLUMNS)
    puzzles, skipped = daily.collect(rows, build)
    days = daily.write_days("car", puzzles, args.root, args.today, SEED,
                            MINIMUM)
    daily.report("car", puzzles, skipped, days, MINIMUM)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
