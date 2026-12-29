"""Builds the daily grocery puzzles from tools/food_items.csv.

    py tools/build_food.py [--today YYYY-MM-DD] [--root PATH] [--no-images]

Each product's photo is downloaded once. A row with photo_url and photo_page
both empty uses your own picture, img/food/<id>.jpg. Days up to today's are never changed.
"""

import http.client
import math
import re
import sys
import time
import urllib.request
from datetime import date

import daily

SEED = 20261229
MINIMUM = 20
USER_AGENT = "cenko-build/1.0"
PAUSE = 1
TRIES = 3
TIMEOUT = 30
OWN_LIMIT = 300_000
COLUMNS = ("id", "name", "quantity", "note", "price", "price_date",
           "photo_url", "photo_page")
CREDIT = "Foto: Open Food Facts, CC BY-SA 3.0"
MONTHS = ("januar", "februar", "marec", "april", "maj", "junij", "julij",
          "avgust", "september", "oktober", "november", "december")
# A decimal comma or point, or Slovenian thousands dots before a decimal comma.
# "1.234" alone could mean either, so it is refused.
PRICE = re.compile(r"[0-9]+([.,][0-9]{1,2})?|[0-9]{1,3}(\.[0-9]{3})+,[0-9]{1,2}")

ISO_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
SLOVENE_DATE = re.compile(r"([0-9]{1,2})\.\s*([0-9]{1,2})\.\s*([0-9]{4})")


def parse_price(text):
    text = text.strip().strip("€").strip()
    if not PRICE.fullmatch(text):
        return None
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    return float(text) or None


def parse_date(text):
    """'2026-12-29' or the Slovenian '29. 12. 2026'; ValueError otherwise."""
    found = ISO_DATE.fullmatch(text)
    if found:
        year, month, day = map(int, found.groups())
    else:
        found = SLOVENE_DATE.fullmatch(text)
        if not found:
            raise ValueError(f"not a date: {text!r}")
        day, month, year = map(int, found.groups())
    return date(year, month, day)


def month_sl(text):
    day = parse_date(text)
    return f"{MONTHS[day.month - 1]} {day.year}"


def is_own_picture(row):
    """Both cells empty: the picture is our own, and nobody is credited."""
    return not row.get("photo_url") and not row.get("photo_page")


def food_puzzle(row):
    price = parse_price(row.get("price", ""))
    try:
        month = month_sl(row.get("price_date", ""))
    except ValueError:
        return None
    if price is None:
        return None
    sub = f"redna cena, {month}"
    if row.get("note"):
        sub = f"{row['note']} · {sub}"
    own = is_own_picture(row)
    return {
        "title": ", ".join(filter(None, (row.get("name"), row.get("quantity")))),
        "sub": sub,
        "answer": price, "decimals": 2, "label": "Cena v trgovini",
        "img": f"img/food/{row['id']}.jpg",
        "credit": "" if own else CREDIT,
        "creditUrl": None if own else row.get("photo_page") or None,
    }


def download(url, path):
    """Saves the picture at `url`. Returns None, or why it could not."""
    if not url.startswith(("https://", "http://")):
        return "no photo_url"
    for _ in range(TRIES):
        time.sleep(PAUSE)
        try:
            request = urllib.request.Request(
                url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                body = response.read()
        except (OSError, ValueError, http.client.HTTPException) as error:
            reason = f"download failed ({error})"
            continue
        if not body.startswith(b"\xff\xd8"):
            reason = "download is not a JPEG"
            continue
        daily.write_bytes(path, body)
        return None
    return reason


def own_picture_problem(path):
    """Why the hand-made picture cannot be used, or None."""
    if not path.is_file():
        return "ni slike (no picture)"
    if not daily.is_jpeg(path):
        return "picture is not a JPEG"
    size = path.stat().st_size
    if size > OWN_LIMIT:
        return (f"picture is {math.ceil(size / 1000)} kB, "
                f"the limit is {OWN_LIMIT // 1000} kB")
    return None


def main(argv=None):
    args = daily.arguments(__doc__.splitlines()[0], argv, images_option=True)

    def build(row):
        puzzle = food_puzzle(row)
        if not puzzle:
            return None, ("no usable price"
                          if parse_price(row.get("price", "")) is None
                          else "no usable price_date")
        if not row.get("name"):
            return None, "no name"
        path = args.root / puzzle["img"]
        if is_own_picture(row):
            reason = own_picture_problem(path)
            return (None, reason) if reason else (puzzle, None)
        # A half-edited row could publish a downloaded photo with no credit.
        if not row.get("photo_url"):
            return None, ("photo_url is empty but photo_page is not; for your "
                          "own picture, clear photo_page as well and put your "
                          f"file at {puzzle['img']}")
        # The licence asks for a link with the credit.
        if not puzzle["creditUrl"]:
            return None, "no photo_page (the credit needs its link)"
        if not args.no_images and not daily.is_jpeg(path):
            reason = download(row["photo_url"], path)
            if reason:
                return None, reason
        return puzzle, None

    rows = daily.read_rows(args.root / "tools" / "food_items.csv",
                           COLUMNS)
    puzzles, skipped = daily.collect(rows, build)
    days = daily.write_days("food", puzzles, args.root, args.today, SEED,
                            MINIMUM)
    daily.report("food", puzzles, skipped, days, MINIMUM)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
