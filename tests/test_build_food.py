import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import build_food as bf

COLUMNS = ("id,name,quantity,note,barcode,price,price_date,photo_url,"
           "photo_page,checked").split(",")
ROW = {
    "id": "alpsko-mleko-35-1l", "name": "Alpsko mleko 3,5 %",
    "quantity": "1 l", "note": "", "barcode": "3838800040578",
    "price": "1,19", "price_date": "2026-12-29",
    "photo_url": "https://example.org/a.jpg",
    "photo_page": "https://world.openfoodfacts.org/product/3838800040578",
    "checked": "",
}
JPEG = b"\xff\xd8\xff\xe0picture"


def rows(n, **changes):
    return [ROW | {"id": f"item-{i}", "photo_url": f"https://example.org/{i}.jpg"}
            | changes for i in range(n)]


class Price(unittest.TestCase):
    def test_read(self):
        for text, value in (("1,19", 1.19), ("1.19", 1.19), (" 2,5 € ", 2.5),
                            ("€ 3", 3.0), ("1.234,50", 1234.5)):
            self.assertEqual(bf.parse_price(text), value, text)

    def test_refused(self):
        for text in ("", "abc", "0", "0,00", "-1", "1 19", "1,195", "1.234",
                     "1,234.50", "1 234,50", "1,19 €/kg", "nan", "inf", "1e3"):
            self.assertIsNone(bf.parse_price(text), text)


class Month(unittest.TestCase):
    def test_all_twelve(self):
        names = ("januar februar marec april maj junij julij avgust "
                 "september oktober november december").split()
        for number, name in enumerate(names, 1):
            self.assertEqual(bf.month_sl(f"2026-{number:02}-01"),
                             f"{name} 2026")


class Dates(unittest.TestCase):
    def test_both_forms(self):
        for text, day in (("2026-12-29", date(2026, 12, 29)),
                          ("29. 12. 2026", date(2026, 12, 29)),
                          ("29.12.2026", date(2026, 12, 29)),
                          ("1. 2. 2027", date(2027, 2, 1)),
                          ("01.02.2027", date(2027, 2, 1))):
            self.assertEqual(bf.parse_date(text), day, text)
        self.assertEqual(
            bf.food_puzzle(ROW | {"price_date": "1. 2. 2027"})["sub"],
            "redna cena, februar 2027")

    def test_refused(self):
        for text in ("", "31. 2. 2027", "2027-02-31", "29. 12. 26",
                     "29/12/2026", "29. 12.", "12. 29. 2026", "20261229",
                     "2026-W53-1", "29. 12. 2026."):
            self.assertIsNone(
                bf.food_puzzle(ROW | {"price_date": text}), text)


class Puzzle(unittest.TestCase):
    def test_full_row(self):
        self.assertEqual(bf.food_puzzle(ROW), {
            "title": "Alpsko mleko 3,5 %, 1 l",
            "sub": "redna cena, december 2026",
            "answer": 1.19, "decimals": 2, "label": "Cena v trgovini",
            "img": "img/food/alpsko-mleko-35-1l.jpg",
            "credit": "Foto: Open Food Facts, CC BY-SA 3.0",
            "creditUrl": "https://world.openfoodfacts.org/product/3838800040578",
        })

    def test_note(self):
        self.assertEqual(bf.food_puzzle(ROW | {"note": "mleta kava"})["sub"],
                         "mleta kava · redna cena, december 2026")

    def test_own_picture_has_no_credit(self):
        got = bf.food_puzzle(ROW | {"photo_url": "", "photo_page": ""})
        self.assertEqual((got["credit"], got["creditUrl"]), ("", None))
        got = bf.food_puzzle(ROW | {"photo_url": ""})
        self.assertEqual(got["credit"], bf.CREDIT)

    def test_missing_or_bad(self):
        for changes in ({"price": ""}, {"price": "x"}, {"price_date": ""},
                        {"price_date": "31. 2. 2027"}):
            self.assertIsNone(bf.food_puzzle(ROW | changes), changes)


class Main(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "data").mkdir()
        (self.root / "data" / "manifest.json").write_text(
            json.dumps({"start": "2026-12-29", "games": {}}), "utf-8")
        (self.root / "tools").mkdir()

    def run_main(self, items, *extra):
        path = self.root / "tools" / "food_items.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, COLUMNS + ["extra"])
            writer.writeheader()
            writer.writerows(items)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            bf.main(["--today", "2026-12-29", "--root", str(self.root), *extra])
        return out.getvalue()

    def days(self):
        path = self.root / "data" / "manifest.json"
        return json.loads(path.read_text("utf-8"))["games"]["food"]["days"]

    def used(self):
        return {json.loads(p.read_text("utf-8"))["id"]
                for p in (self.root / "data" / "food").glob("*.json")}

    def test_no_images(self):
        bad = [ROW | {"id": "no-price", "price": ""},
               ROW | {"id": "item-0", "price": "9,99"},
               ROW | {"id": "../x"},
               ROW | {"id": "no-date", "price_date": "31. 2. 2027"},
               ROW | {"id": "no-page", "photo_page": ""}]
        with mock.patch("urllib.request.urlopen") as urlopen:
            out = self.run_main(rows(21) + bad, "--no-images")
        urlopen.assert_not_called()
        self.assertEqual(self.days(), 731)
        self.assertEqual(self.used(), {f"item-{i}" for i in range(21)})
        self.assertIn("21 rows used, 5 skipped", out)
        for text in ("no-price: no usable price", "item-0: duplicate id",
                     "no-date: no usable price_date",
                     "../x: bad id", "no-page: no photo_page"):
            self.assertIn(text, out)

    def stopped(self, text):
        """Runs on a bad list; returns the message, checks nothing changed."""
        (self.root / "tools" / "food_items.csv").write_text(
            text, "utf-8", newline="")
        before = sorted((p, p.read_bytes()) for p in self.root.rglob("*")
                        if p.is_file())
        with self.assertRaises(SystemExit) as stop, \
                mock.patch("urllib.request.urlopen") as urlopen:
            bf.main(["--today", "2026-12-29", "--root", str(self.root)])
        urlopen.assert_not_called()
        self.assertEqual(before, sorted(
            (p, p.read_bytes()) for p in self.root.rglob("*") if p.is_file()))
        # A string code is printed and exits with status 1.
        self.assertIsInstance(stop.exception.code, str)
        return stop.exception.code

    def test_bad_lists_write_nothing(self):
        self.run_main(rows(21), "--no-images")
        head = ",".join(COLUMNS) + "\n"
        shifted = head + "a,Mleko,1 l,,1,1,19,2026-12-29,u,p,\n"
        self.assertIn("food_items.csv, line 2", self.stopped(shifted))
        self.assertIn("price_date",
                      self.stopped(head.replace("price_date", "date")))
        self.assertEqual(self.days(), 731)

    def test_semicolons(self):
        path = self.root / "tools" / "food_items.csv"
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, COLUMNS, delimiter=";")
            writer.writeheader()
            writer.writerows(rows(21))
        with contextlib.redirect_stdout(io.StringIO()):
            bf.main(["--today", "2026-12-29", "--root", str(self.root),
                     "--no-images"])
        self.assertEqual(self.days(), 731)

    def test_a_broken_picture_is_downloaded_again(self):
        folder = self.root / "img" / "food"
        folder.mkdir(parents=True)
        (folder / "item-0.jpg").write_bytes(b"")
        (folder / "item-1.jpg").write_bytes(b"<html>")
        with mock.patch("urllib.request.urlopen",
                        lambda request, timeout: io.BytesIO(JPEG)), \
                mock.patch("time.sleep"):
            self.run_main(rows(21))
        for name in ("item-0.jpg", "item-1.jpg"):
            self.assertEqual((folder / name).read_bytes(), JPEG)

    def test_own_pictures(self):
        folder = self.root / "img" / "food"
        folder.mkdir(parents=True)
        own = {"photo_url": "", "photo_page": ""}
        items = rows(20) + [ROW | own | {"id": name} for name in
                            ("mine", "limit", "gone", "big", "text")]
        for i in range(20):
            (folder / f"item-{i}.jpg").write_bytes(JPEG)
        (folder / "mine.jpg").write_bytes(JPEG)
        (folder / "limit.jpg").write_bytes(JPEG.ljust(300_000, b"x"))
        (folder / "big.jpg").write_bytes(JPEG.ljust(400_000, b"x"))
        (folder / "text.jpg").write_bytes(b"<html>")
        with mock.patch("urllib.request.urlopen") as urlopen:
            out = self.run_main(items)
        urlopen.assert_not_called()
        self.assertEqual(self.used(), {f"item-{i}" for i in range(20)}
                         | {"mine", "limit"})
        for text in ("22 rows used, 3 skipped", "gone: ni slike (no picture)",
                     "big: picture is 400 kB, the limit is 300 kB",
                     "text: picture is not a JPEG"):
            self.assertIn(text, out)
        puzzles = {d["id"]: d for d in (
            json.loads(p.read_text("utf-8"))
            for p in (self.root / "data" / "food").glob("*.json"))}
        self.assertEqual(
            (puzzles["mine"]["credit"], puzzles["mine"]["creditUrl"]),
            ("", None))
        self.assertEqual(
            (puzzles["item-0"]["credit"], puzzles["item-0"]["creditUrl"]),
            (bf.CREDIT, ROW["photo_page"]))

    def test_half_edited_rows_are_skipped(self):
        folder = self.root / "img" / "food"
        folder.mkdir(parents=True)
        items = rows(20) + [ROW | {"id": "no-url", "photo_url": ""},
                            ROW | {"id": "no-page", "photo_page": ""}]
        for row in items:
            (folder / f"{row['id']}.jpg").write_bytes(JPEG)
        for extra in ((), ("--no-images",)):
            with mock.patch("urllib.request.urlopen") as urlopen:
                out = self.run_main(items, *extra)
            urlopen.assert_not_called()
            self.assertEqual(self.used(), {f"item-{i}" for i in range(20)})
            self.assertIn("20 rows used, 2 skipped", out)
            self.assertIn(
                "no-url: photo_url is empty but photo_page is not; for your own "
                "picture, clear photo_page as well and put your file at "
                "img/food/no-url.jpg", out)
            self.assertIn("no-page: no photo_page (the credit needs its link)",
                          out)

    def test_download_once_and_failures_are_skipped(self):
        calls = []

        def urlopen(request, timeout):
            url = request.full_url
            calls.append(url)
            self.assertEqual(request.get_header("User-agent"), "cenko-build/1.0")
            if url.endswith("/0.jpg"):
                raise OSError("refused")
            if url.endswith("/1.jpg"):
                return io.BytesIO(b"<html>not a picture</html>")
            return io.BytesIO(JPEG)

        folder = self.root / "img" / "food"
        folder.mkdir(parents=True)
        (folder / "item-2.jpg").write_bytes(JPEG)
        with mock.patch("urllib.request.urlopen", urlopen), \
                mock.patch("time.sleep") as sleep:
            out = self.run_main(rows(23))
        self.assertEqual(calls.count("https://example.org/0.jpg"), 3)
        self.assertEqual(calls.count("https://example.org/1.jpg"), 3)
        self.assertNotIn("https://example.org/2.jpg", calls)
        self.assertEqual(sleep.call_args_list, [mock.call(1)] * len(calls))
        self.assertEqual(self.used(), {f"item-{i}" for i in range(2, 23)})
        self.assertIn("21 rows used, 2 skipped", out)
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         sorted(f"item-{i}.jpg" for i in range(2, 23)))


if __name__ == "__main__":
    unittest.main()
