import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import build_car as bc

COLUMNS = ("id,kind,make,model,trim,engine,year,km,price,price_date,source_url,"
           "source_quote,photo_file,photo_author,photo_licence,"
           "photo_licence_url").split(",")
NEW = {
    "id": "skoda-octavia-combi", "kind": "new", "make": "Škoda",
    "model": "Octavia Combi", "trim": "Selection", "engine": "1.5 TSI 85 kW",
    "year": "", "km": "", "price": "30990", "price_date": "2026-12-01",
    "photo_file": "File:Skoda Octavia IV Combi IMG 3099.jpg",
    "photo_author": "Alexander Migl", "photo_licence": "CC BY-SA 4.0",
}
USED = NEW | {"id": "used-one", "kind": "used", "year": "2017", "km": "142000",
              "engine": "2.0 TDI", "price": "12500"}


JPEG = b"\xff\xd8\xff\xe0picture"


class Puzzle(unittest.TestCase):
    def test_new(self):
        self.assertEqual(bc.car_puzzle(NEW), {
            "title": "Škoda Octavia Combi",
            "sub": "nov · Selection · 1.5 TSI 85 kW",
            "answer": 30990, "decimals": 0, "label": "Cena po ceniku",
            "img": "img/car/skoda-octavia-combi.jpg",
            "credit": "Foto: Alexander Migl, CC BY-SA 4.0, "
                      "Wikimedia Commons (pomanjšano)",
            "creditUrl": "https://commons.wikimedia.org/wiki/"
                         "File:Skoda_Octavia_IV_Combi_IMG_3099.jpg",
        })

    def test_used(self):
        got = bc.car_puzzle(USED)
        self.assertEqual(got["sub"], "rabljen · 2017 · 142.000 km · 2.0 TDI")
        self.assertEqual(got["label"], "Cena v oglasu")
        self.assertEqual(got["answer"], 12500)

    def test_file_title_is_encoded(self):
        got = bc.car_puzzle(NEW | {"photo_file": "Škoda (x), a?.jpg"})
        self.assertEqual(got["creditUrl"],
                         "https://commons.wikimedia.org/wiki/"
                         "File:%C5%A0koda_%28x%29%2C_a%3F.jpg")

    def test_photo_file_forms(self):
        want = "https://commons.wikimedia.org/wiki/File:%C5%A0koda_1.jpg"
        for text in ("Škoda 1.jpg", "file:Škoda_1.jpg", "FILE: Škoda 1.jpg",
                     "File:%C5%A0koda_1.jpg", "File%3A%C5%A0koda%201.jpg"):
            got = bc.car_puzzle(NEW | {"photo_file": text})
            self.assertEqual(got["creditUrl"], want, text)
        for text in ("https://commons.wikimedia.org/wiki/File:A.jpg",
                     "https%3A%2F%2Fexample.org%2Fa.jpg", "File:"):
            self.assertIsNone(bc.car_puzzle(NEW | {"photo_file": text}), text)
            self.assertIn("photo_file",
                          bc.problem(NEW | {"photo_file": text}))

    def test_price(self):
        for text in ("30.990", " 30990 € "):
            self.assertEqual(bc.car_puzzle(NEW | {"price": text})["answer"],
                             30990, text)
        for text in ("", "0", "-5", "30990,50", "30,990", "30 990", "30.99",
                     "od 30990"):
            self.assertIsNone(bc.car_puzzle(NEW | {"price": text}), text)

    def test_missing(self):
        for name in ("photo_file", "photo_author", "photo_licence"):
            self.assertIsNone(bc.car_puzzle(NEW | {name: ""}), name)
        self.assertIsNone(bc.car_puzzle(NEW | {"kind": "lease"}))
        self.assertIsNone(bc.car_puzzle(USED | {"km": ""}))
        self.assertIsNone(bc.car_puzzle(USED | {"year": ""}))


class Main(unittest.TestCase):
    def test_rows_without_a_picture_are_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("data", "tools", "img/car"):
                (root / name).mkdir(parents=True)
            manifest = root / "data" / "manifest.json"
            manifest.write_text(
                json.dumps({"start": "2026-12-29", "games": {}}), "utf-8")
            rows = [NEW | {"id": f"car-{i}"} for i in range(24)]
            with (root / "tools" / "car_items.csv").open(
                    "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, COLUMNS)
                writer.writeheader()
                writer.writerows(rows)
            for i in range(3, 24):
                (root / "img" / "car" / f"car-{i}.jpg").write_bytes(JPEG)
            (root / "img" / "car" / "car-1.jpg").write_bytes(b"")
            (root / "img" / "car" / "car-2.jpg").write_bytes(b"<html>")
            out = io.StringIO()
            with mock.patch("urllib.request.urlopen") as urlopen, \
                    contextlib.redirect_stdout(out):
                bc.main(["--today", "2026-12-29", "--root", folder])
            urlopen.assert_not_called()
            used = {json.loads(p.read_text("utf-8"))["id"]
                    for p in (root / "data" / "car").glob("*.json")}
            self.assertEqual(used, {f"car-{i}" for i in range(3, 24)})
            games = json.loads(manifest.read_text("utf-8"))["games"]
            self.assertEqual(games["car"], {"days": 731})
            self.assertIn("21 rows used, 3 skipped", out.getvalue())
            self.assertIn("car-0: no picture", out.getvalue())
            self.assertIn("car-2: picture is not a JPEG", out.getvalue())

    def test_bad_lists_write_nothing(self):
        head = ",".join(COLUMNS) + "\n"
        shifted = head + ("x,new,Škoda,Fabia,Selection,1.0 TSI,,,30,990,"
                          "2026-10-01,u,q,Fabia.jpg,A,CC BY-SA 4.0,l\n")
        for text, message in (
                (shifted, "car_items.csv, line 2: 17 fields"),
                (head.replace(",price,", ",cena,"), "missing columns: price")):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                for name in ("data", "tools"):
                    (root / name).mkdir()
                manifest = root / "data" / "manifest.json"
                body = b'{"start": "2026-12-29", "games": {"car": {"days": 7}}}'
                manifest.write_bytes(body)
                (root / "tools" / "car_items.csv").write_text(text, "utf-8")
                with self.assertRaises(SystemExit) as stop:
                    bc.main(["--today", "2026-12-29", "--root", folder])
                self.assertIn(message, stop.exception.code)
                self.assertEqual(manifest.read_bytes(), body)
                self.assertEqual(list((root / "data").iterdir()), [manifest])


if __name__ == "__main__":
    unittest.main()
