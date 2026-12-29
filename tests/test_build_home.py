import csv
import io
import json
import math
import random
import sys
import tempfile
import unittest
import zipfile
from collections import Counter
from datetime import date
from email.message import Message
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import build_home as bh

TODAY = date(2026, 12, 29)

SALE = {
    "ID_POSLA": "1", "VRSTA_KUPOPRODAJNEGA_POSLA": "1",
    "DATUM_SKLENITVE_POGODBE": "14.04.2025",
    "POGODBENA_CENA_ODSKODNINA": "239000", "TRZNOST_POSLA": "5",
}
FLAT = {
    "ID_POSLA": "1", "SIFRA_KO": "2100", "STEVILKA_STAVBE": "77",
    "POVRSINA_DELA_STAVBE": "80", "DEJANSKA_RABA_DELA_STAVBE": "2 - stanovanje",
    "PROSTORI_DELA_STAVBE": " bivalni prostor | klet", "IME_KO": "KLANEC", "OBCINA": "KRANJ", "NASELJE": "KRANJ",
    "ULICA": "SKRIVNA ULICA", "HISNA_STEVILKA": "987",
    "VRSTA_DELA_STAVBE": "2", "LETO_IZGRADNJE_DELA_STAVBE": "1986",
    "STAVBA_JE_DOKONCANA": "1", "EVIDENTIRANOST_DELA_STAVBE": "1",
    "PRODANI_DELEZ_DELA_STAVBE": "1/1", "UPORABNA_POVRSINA": "74.1",
    "E_CENTROID": "451000.5", "N_CENTROID": "122000.5",
}
HOUSE = dict(FLAT, VRSTA_DELA_STAVBE="1", UPORABNA_POVRSINA="146.4",
             POVRSINA_DELA_STAVBE="200",
             DEJANSKA_RABA_DELA_STAVBE="1 - stanovanje v enostanovanjski stavbi",
             LETO_IZGRADNJE_DELA_STAVBE="1981")
GARAGE = dict(FLAT, VRSTA_DELA_STAVBE="3", UPORABNA_POVRSINA="",
              LETO_IZGRADNJE_DELA_STAVBE="")
LAND = {"ID_POSLA": "1", "PRODANI_DELEZ_PARCELE": "1/1", "POVRSINA_PARCELE": "400"}


def run(sale=None, parts=None, land=None):
    return bh.candidates(
        {"1": dict(SALE, **(sale or {}))},
        {"1": [FLAT] if parts is None else parts},
        {"1": land} if land else {},
        TODAY)


def write_zip(path, posli, parts, land, stamp="20261226", year=2025):
    with zipfile.ZipFile(path, "w") as z:
        for name, rows, sample in (("POSLI", posli, SALE),
                                   ("DELISTAVB", parts, FLAT),
                                   ("ZEMLJISCA", land, LAND)):
            out = io.StringIO()
            writer = csv.DictWriter(out, list(rows[0] if rows else sample),
                                    lineterminator="\r\n")
            writer.writeheader()
            writer.writerows(rows)
            z.writestr(f"ETN_SLO_{year}_KPP_KPP_{name}_{stamp}.csv",
                       out.getvalue().encode("utf-8-sig"))


class Names(unittest.TestCase):
    def test_nice_name(self):
        for raw, nice in {
            "TRNOVSKO PREDMESTJE": "Trnovsko predmestje",
            "VRHPOLJE PRI KAMNIKU": "Vrhpolje pri Kamniku",
            "NOVO MESTO": "Novo mesto",
            "STARI TRG PRI LOŽU": "Stari trg pri Ložu",
            "ŠKOFJA LOKA": "Škofja Loka",
            "ŠMARJE-SAP": "Šmarje-Sap",
            "GORENJA VAS-POLJANE": "Gorenja vas-Poljane",
            "IDRIJA - MESTO": "Idrija - mesto",
            "BRINJE II": "Brinje II",
            "MIKLAVŽ NA DRAVSKEM POLJU": "Miklavž na Dravskem polju",
            "ŠMIHEL PRI NOVEM MESTU": "Šmihel pri Novem mestu",
            "LOŠKA DOLINA": "Loška dolina",
            "ROŽNA DOLINA": "Rožna Dolina",
            "LENART V SLOV. GORICAH": "Lenart v Slovenskih goricah",
            "SV. TRIJE KRALJI V SLOV. GOR.": "Sveti Trije Kralji v Slovenskih goricah",
            "ŠEMPETER V SAVINJ. DOLINI": "Šempeter v Savinjski dolini",
            "ROŠPOH - DEL": "Rošpoh",
            "KOROŠKA VRATA": "Koroška vrata",
            "": "",
        }.items():
            self.assertEqual(bh.nice_name(raw), nice)

    def test_place_name(self):
        for args, nice in {
            ("LJUBLJANA", "LJUBLJANA", "TRNOVSKO PREDMESTJE"):
                "Ljubljana, Trnovsko predmestje",
            ("MOSTE", "KOMENDA", "MOSTE"): "Moste, Komenda",
            ("VELENJE", "VELENJE", "VELENJE"): "Velenje",
            ("SV. TROJICA V SLOV. GORICAH", "SVETA TROJICA V SLOVENSKIH GORICAH",
             "SV. TROJICA V SLOV. GORICAH"): "Sveta Trojica v Slovenskih goricah",
        }.items():
            self.assertEqual(bh.place_name(*args), nice)

    def test_second_part_that_repeats_the_town_is_dropped(self):
        for (town, municipality, ko), nice in {
            ("MARIBOR", "MARIBOR", "MARIBOR GRAD"): "Maribor",
            ("LJUBLJANA", "LJUBLJANA", "LJUBLJANA MESTO"): "Ljubljana",
            ("GROSUPLJE", "GROSUPLJE", "GROSUPLJE NASELJE"): "Grosuplje",
            ("HRASTNIK", "HRASTNIK", "HRASTNIK MESTO"): "Hrastnik",
            ("HRASTNIK", "HRASTNIK", "HRASTNIK-MESTO"): "Hrastnik",
            ("IDRIJA", "IDRIJA", "IDRIJA - MESTO"): "Idrija",
            ("ZAGORJE OB SAVI", "ZAGORJE OB SAVI", "ZAGORJE MESTO"):
                "Zagorje ob Savi",
            ("ŠENTJUR", "ŠENTJUR", "ŠENTJUR PRI CELJU"): "Šentjur",
            ("RAVNE NA KOROŠKEM", "RAVNE NA KOROŠKEM", "RAVNE"):
                "Ravne na Koroškem",
            ("ŠMARTNO PRI LITIJI", "ŠMARTNO PRI LITIJI", "ŠMARTNO"):
                "Šmartno pri Litiji",
            ("LENART V SLOV. GORICAH", "LENART", "LENART"):
                "Lenart v Slovenskih goricah",
            ("MIREN", "MIREN-KOSTANJEVICA", "MIREN"): "Miren",
        }.items():
            self.assertEqual(bh.place_name(town, municipality, ko), nice)

    def test_second_part_that_only_looks_alike_stays(self):
        for args, nice in {
            ("NOVA VAS", "NOVA GORICA", "X"): "Nova vas, Nova Gorica",
            ("SLOVENSKA VAS", "SLOVENSKA BISTRICA", "X"):
                "Slovenska vas, Slovenska Bistrica",
            ("ŠMARTNO OB DRETI", "ŠMARTNO OB PAKI", "X"):
                "Šmartno ob Dreti, Šmartno ob Paki",
            ("KRANJ", "KRANJ", "KRANJSKA GORA"): "Kranj, Kranjska Gora",
        }.items():
            self.assertEqual(bh.place_name(*args), nice)


class LoadYear(unittest.TestCase):
    def test_reads_rows_and_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ETN_SLO_2025_KPP_20261226.zip"
            write_zip(path, [SALE], [FLAT, GARAGE], [LAND])
            posli, parts, land, stamp = bh.load_year(path)
        self.assertEqual(posli["1"]["POGODBENA_CENA_ODSKODNINA"], "239000")
        self.assertEqual([p["VRSTA_DELA_STAVBE"] for p in parts["1"]], ["2", "3"])
        self.assertEqual(len(land["1"]), 1)
        self.assertEqual(stamp, date(2026, 12, 26))

    def test_missing_columns_are_named(self):
        def without(row, *names):
            return {k: v for k, v in row.items() if k not in names}

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ETN_SLO_2025_KPP_20261226.zip"
            write_zip(path, [SALE], [without(FLAT, "IME_KO", "N_CENTROID")], [LAND])
            with self.assertRaises(SystemExit) as stop:
                bh.load_year(path)
            for word in ("DELISTAVB", "IME_KO", "N_CENTROID"):
                self.assertIn(word, str(stop.exception))
            write_zip(path, [SALE], [FLAT], [without(LAND, "PRODANI_DELEZ_PARCELE")])
            with self.assertRaises(SystemExit) as stop:
                bh.load_year(path)
            self.assertIn("PRODANI_DELEZ_PARCELE", str(stop.exception))


class Candidates(unittest.TestCase):
    def test_clean_flat(self):
        [c] = run()
        self.assertEqual(
            {k: c[k] for k in ("kind", "price", "area", "built", "sold", "land")},
            {"kind": "flat", "price": 239000, "area": 74, "built": 1986,
             "sold": 2025, "land": 0})
        self.assertEqual((c["obcina"], c["naselje"], c["ko"]),
                         ("KRANJ", "KRANJ", "KLANEC"))
        self.assertEqual((c["e"], c["n"]), (451000.5, 122000.5))

    def test_rejected_sales(self):
        for change in (
            {"VRSTA_KUPOPRODAJNEGA_POSLA": "4"},
            {"TRZNOST_POSLA": "3"},
            {"TRZNOST_POSLA": "2"},
            {"POGODBENA_CENA_ODSKODNINA": "20000"},
            {"POGODBENA_CENA_ODSKODNINA": str(12000 * 74)},
            {"POGODBENA_CENA_ODSKODNINA": ""},
            {"POGODBENA_CENA_ODSKODNINA": "nan"},
            {"DATUM_SKLENITVE_POGODBE": "29.06.2024"},
            {"DATUM_SKLENITVE_POGODBE": ""},
            {"DATUM_SKLENITVE_POGODBE": "31.02.2025"},
        ):
            with self.subTest(change):
                self.assertEqual(run(sale=change), [])

    def test_rejected_flats(self):
        for change in (
            {"PRODANI_DELEZ_DELA_STAVBE": "1/2"},
            {"PRODANI_DELEZ_DELA_STAVBE": ""},
            {"UPORABNA_POVRSINA": "15"},
            {"UPORABNA_POVRSINA": ""},
            {"E_CENTROID": "", "N_CENTROID": ""},
            {"STAVBA_JE_DOKONCANA": "0"},
            {"EVIDENTIRANOST_DELA_STAVBE": "0"},
            {"LETO_IZGRADNJE_DELA_STAVBE": ""},
            {"LETO_IZGRADNJE_DELA_STAVBE": "1400"},
            {"LETO_IZGRADNJE_DELA_STAVBE": "2026"},
            {"VRSTA_DELA_STAVBE": ""},
            {"NASELJE": ""},
            {"POVRSINA_DELA_STAVBE": "124"},
            {"POVRSINA_DELA_STAVBE": ""},
            {"DEJANSKA_RABA_DELA_STAVBE": "3 - oskrbovano stanovanje"},
            {"PROSTORI_DELA_STAVBE": " bivalni prostor | nedokončan prostor"},
        ):
            with self.subTest(change):
                self.assertEqual(run(parts=[dict(FLAT, **change)]), [])

    def test_flat_with_extras_is_rejected(self):
        self.assertEqual(run(parts=[FLAT, FLAT]), [])
        self.assertEqual(run(parts=[FLAT, GARAGE]), [])
        self.assertEqual(run(land=[LAND]), [])
        self.assertEqual(run(parts=[]), [])

    def test_house_with_two_land_rows(self):
        [c] = run(parts=[HOUSE],
                  land=[LAND, dict(LAND, POVRSINA_PARCELE="300")])
        self.assertEqual((c["kind"], c["area"], c["land"]), ("house", 146, 700))

    def test_house_market_code_2(self):
        self.assertEqual(len(run(sale={"TRZNOST_POSLA": "2"}, parts=[HOUSE])), 1)

    def test_house_price_floor(self):
        def sold(per_m2, built):
            return run(sale={"POGODBENA_CENA_ODSKODNINA": str(per_m2 * 146.4)},
                       parts=[dict(HOUSE, LETO_IZGRADNJE_DELA_STAVBE=built)])

        self.assertEqual(sold(990, "1981"), [])
        self.assertEqual(len(sold(1010, "1981")), 1)
        self.assertEqual(len(sold(1010, "1999")), 1)
        self.assertEqual(sold(1290, "2000"), [])
        self.assertEqual(len(sold(1310, "2000")), 1)

    def test_confirmed_and_id(self):
        [c] = run()
        self.assertEqual((c["id"], c["confirmed"]), ("1", False))
        [c] = run(sale={"TRZNOST_POSLA": "1"})
        self.assertTrue(c["confirmed"])

    def test_rejected_houses(self):
        self.assertEqual(run(parts=[HOUSE, GARAGE]), [])
        self.assertEqual(
            run(parts=[dict(HOUSE, POVRSINA_DELA_STAVBE="250")]), [])
        self.assertEqual(
            run(parts=[HOUSE], land=[dict(LAND, POVRSINA_PARCELE="3000")]), [])
        self.assertEqual(
            run(parts=[HOUSE], land=[dict(LAND, POVRSINA_PARCELE="")]), [])
        self.assertEqual(
            run(parts=[HOUSE], land=[dict(LAND, PRODANI_DELEZ_PARCELE="1/3")]), [])
        self.assertEqual(
            run(parts=[dict(HOUSE, PRODANI_DELEZ_DELA_STAVBE="1/2")]), [])
        self.assertEqual(run(parts=[HOUSE, FLAT]), [])

    def test_odd_but_valid_values(self):
        self.assertEqual(
            len(run(parts=[dict(FLAT, PRODANI_DELEZ_DELA_STAVBE="1")])), 1)
        [c] = run(sale={"POGODBENA_CENA_ODSKODNINA": "239000.50"})
        self.assertIsInstance(c["price"], int)


def synthetic():
    out = []
    for i in range(300):
        town = "LJUBLJANA" if i < 200 else f"KRAJ {'ABCDEFGHIJ'[i % 10]}"
        out.append({"kind": "house" if i % 2 else "flat", "price": 100000 + i,
                    "id": str(i), "confirmed": False,
                    "area": 60 + i // 100, "built": 1900 + i % 100, "sold": 2025, "obcina": town,
                    "naselje": town, "ko": town, "e": 450000.0, "n": 120000.0,
                    "land": 0})
    return out


class Select(unittest.TestCase):
    def test_rules(self):
        picked = bh.select(synthetic(), 100, 7, set())
        self.assertEqual(len(picked), 100)
        self.assertEqual(len({c["price"] for c in picked}), 100)
        towns = [c["obcina"] for c in picked]
        self.assertLessEqual(max(Counter(towns).values()), 15)
        self.assertTrue(all(a != b for a, b in zip(towns, towns[1:])))
        houses = sum(c["kind"] == "house" for c in picked)
        self.assertTrue(25 <= houses <= 35, houses)

    def test_same_seed_same_list(self):
        self.assertEqual(bh.select(synthetic(), 100, 7, set()),
                         bh.select(synthetic(), 100, 7, set()))
        self.assertNotEqual(bh.select(synthetic(), 100, 7, set()),
                            bh.select(synthetic(), 100, 8, set()))

    def test_taken_is_left_out(self):
        first = bh.select(synthetic(), 50, 7, set())
        taken = {c["id"] for c in first}
        second = bh.select(synthetic(), 50, 7, taken)
        self.assertEqual(len(second), 50)
        self.assertFalse(taken & {c["id"] for c in second})

    def test_same_clues_only_once(self):
        cands = [dict(c, built=1980, area=60) for c in synthetic()]
        picked = bh.select(cands, 20, 7, set())
        clues = [bh.clues(bh.title_of(c), bh.sub_of(c)) for c in picked]
        self.assertEqual(len(set(clues)), len(clues))

    def test_confirmed_sales_come_first(self):
        cands = [dict(c, confirmed=i >= 200 and i % 10 < 4)
                 for i, c in enumerate(synthetic())]
        picked = bh.select(cands, 100, 7, set())
        self.assertEqual(len(picked), 100)
        for kind in ("flat", "house"):
            all_confirmed = sum(c["confirmed"] and c["kind"] == kind for c in cands)
            self.assertEqual(sum(c["confirmed"] and c["kind"] == kind
                                 for c in picked), min(all_confirmed, 30))

    def test_shortfalls(self):
        picked = bh.select(synthetic(), 40, 7, set())
        self.assertEqual(bh.shortfalls(picked, None), [])
        self.assertEqual(len(bh.shortfalls(picked, picked[0]["obcina"])), 1)
        flats = [dict(c, kind="flat") for c in picked]
        self.assertIn("0 houses", bh.shortfalls(flats, None)[0])
        same = [dict(c, obcina="X") for c in picked]
        self.assertEqual(len(bh.shortfalls(same, None)), 1)


class Density(unittest.TestCase):
    def part(self, number, e, n, **more):
        return dict(FLAT, STEVILKA_STAVBE=str(number), E_CENTROID=str(e),
                    N_CENTROID=str(n), **more)

    def test_counts_other_buildings_nearby(self):
        places = {}
        bh.add_buildings(places, {
            "1": [self.part(1, 1000, 1000), self.part(1, 1000, 1000)],
            "2": [self.part(2, 1100, 1000), self.part(3, 1000, 1149),
                  self.part(4, 1000, 1151)],
            "3": [self.part(5, 900, 900, VRSTA_DELA_STAVBE="3"),
                  self.part(6, "", ""), self.part(7, 1100, 1000)]})
        bh.add_buildings(places, {"4": [self.part(2, 1102, 1000)]})
        grid = bh.make_grid(places.values())
        self.assertEqual(bh.neighbours(grid, 1000, 1000), 3)
        self.assertEqual(bh.neighbours(grid, 5000, 5000), 0)
        # around another point, the sold building itself still does not count
        self.assertEqual(bh.buildings(grid, (1050, 1000), 60, (1000, 1000)), 2)


class Frame(unittest.TestCase):
    def test_box_and_circle(self):
        e, n = 451000.5, 122000.5
        from_circle, from_picture = [], []
        for seed in range(200):
            (e0, n0, e1, n1), circle = bh.frame(e, n, random.Random(seed))
            self.assertAlmostEqual(e1 - e0, 720)
            self.assertAlmostEqual(n1 - n0, 300)
            r = circle["r"] * 720
            self.assertAlmostEqual(r, 110, delta=0.1)
            ce, cn = e0 + circle["x"] * 720, n1 - circle["y"] * 300
            from_circle.append(math.hypot(ce - e, cn - n))
            from_picture.append(math.hypot((e0 + e1) / 2 - e, (n0 + n1) / 2 - n))
            self.assertLess(from_circle[-1], r)
            self.assertLessEqual(from_circle[-1], 60.1)
            self.assertLessEqual(from_picture[-1], 60.1)
            self.assertGreaterEqual(ce - r, e0)
            self.assertLessEqual(ce + r, e1)
            self.assertGreaterEqual(cn - r, n0)
            self.assertLessEqual(cn + r, n1)
        self.assertGreater(sum(from_circle) / 200, 5)
        self.assertGreater(sum(from_picture) / 200, 5)


    def test_circle_holds_a_cluster(self):
        e, n = 451000.5, 122000.5
        # all neighbours to the west, so most circles would miss them
        grid = bh.make_grid([(e, n)] + [(e - 100, n + 10 * i) for i in range(-4, 5)])
        for seed in range(100):
            (e0, _, _, n1), circle = bh.frame(e, n, random.Random(seed), grid)
            centre = e0 + circle["x"] * 720, n1 - circle["y"] * 300
            self.assertGreaterEqual(
                bh.buildings(grid, centre, bh.RADIUS + 0.1, (e, n)), bh.MIN_INSIDE)

    def test_no_circle_where_there_is_no_cluster(self):
        grid = bh.make_grid([(1000.0, 1000.0), (1050.0, 1000.0)])
        self.assertIsNone(bh.frame(1000.0, 1000.0, random.Random(1), grid))


class Puzzle(unittest.TestCase):
    circle = {"x": 0.5, "y": 0.5, "r": 0.1528}

    def test_flat(self):
        [c] = run()
        p = bh.puzzle(c, 7, date(2026, 12, 26), self.circle)
        self.assertEqual(p, {
            "title": "Stanovanje, 74 m²",
            "sub": "Kranj, Klanec · zgrajeno 1986 · prodano 2025",
            "answer": 239000, "decimals": 0, "label": "Prodano za",
            "img": "img/home/7.jpg",
            "credit": "Geodetska uprava Republike Slovenije, Evidenca trga "
                      "nepremičnin in ortofoto, stanje 26. 12. 2026",
            "creditUrl": None, "circle": self.circle})
        text = json.dumps(p, ensure_ascii=False).lower()
        for secret in ("skrivna", "987", "id_posla", "ulica", "hisna"):
            self.assertNotIn(secret, text)

    def test_house(self):
        [c] = run(parts=[HOUSE], land=[dict(LAND, POVRSINA_PARCELE="700")])
        p = bh.puzzle(c, 7, date(2026, 12, 26), self.circle)
        self.assertEqual(p["title"], "Hiša, 146 m²")
        self.assertEqual(p["sub"], "Kranj, Klanec · zgrajeno 1981 · "
                                   "parcela 700 m² · prodano 2025")


JPEG = b"\xff\xd8\xff" + b"\0" * 20000 + b"\xff\xd9"


class Main(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        cache = self.root / "tools" / "cache"
        cache.mkdir(parents=True)
        for year in (2024, 2025, 2026):
            sales, parts = [], []
            for i in range(6):
                key = f"{year}{i}"
                town = f"KRAJ {'ABCDEF'[i]}"
                sales.append(dict(SALE, ID_POSLA=key,
                                  POGODBENA_CENA_ODSKODNINA=str(150000 + i + year)))
                parts.append(dict(HOUSE if i % 2 else FLAT, ID_POSLA=key,
                                  OBCINA=town, NASELJE=town,
                                  STEVILKA_STAVBE=key,
                                  LETO_IZGRADNJE_DELA_STAVBE=str(year - 50),
                                  E_CENTROID=str(451000 + year + 100 * i)))
            write_zip(cache / f"ETN_SLO_{year}_KPP_20261226.zip",
                      sales, parts, [], year=year)
        self.data = self.root / "data" / "home"
        self.args = ["--seed", "1", "--start", "2026-12-29",
                     "--url", "https://example.org/", "--today", "2026-12-29"]
        self.said = []
        for patch in (mock.patch.object(bh, "ROOT", self.root),
                      mock.patch.object(bh, "PAUSE", 0),
                      mock.patch.object(bh, "FIRST_YEAR", 2024),
                      mock.patch.object(bh, "MIN_NEIGHBOURS", 0),
                      mock.patch.object(bh, "MIN_INSIDE", 0),
                      mock.patch.object(bh, "print", self.say, create=True),
                      mock.patch.object(bh, "open_url",
                                        side_effect=AssertionError("network"))):
            patch.start()
            self.addCleanup(patch.stop)

    def say(self, *words, **_):
        self.said.append(" ".join(map(str, words)))

    def used(self):
        return json.loads((self.root / "tools/used_home.json").read_text("utf-8"))

    def manifest(self):
        return json.loads((self.root / "data/manifest.json").read_text("utf-8"))

    def test_append_only(self):
        self.data.mkdir(parents=True)
        old = {}
        for n in (1, 2):
            path = self.data / f"{n}.json"
            path.write_bytes(b'{"title":"x",  "sub":"y","answer":%d}' % n)
            old[path] = path.read_bytes()
        (self.root / "data/manifest.json").write_text(json.dumps(
            {"start": "2026-12-29", "url": "https://example.org/",
             "games": {"home": {"days": 2}, "food": {"days": 5},
                       "car": {"days": 6}}}), "utf-8")
        bh.main(["--days", "2", "--no-images", *self.args])
        for path, content in old.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertEqual({p.name for p in self.data.iterdir()},
                         {"1.json", "2.json", "3.json", "4.json"})
        self.assertEqual(self.manifest()["games"],
                         {"home": {"days": 4}, "food": {"days": 5},
                          "car": {"days": 6}})

    def test_second_run_uses_new_sales(self):
        bh.main(["--days", "4", "--no-images", *self.args])
        bh.main(["--days", "4", "--no-images", *self.args])
        seen = [json.loads(p.read_text("utf-8")) for p in self.data.iterdir()]
        self.assertEqual(len(seen), 8)
        self.assertEqual(
            len({(p["answer"], p["title"], p["sub"]) for p in seen}), 8)

    def test_used_sales_are_known_by_id(self):
        bh.main(["--days", "4", "--no-images", *self.args])
        used = self.used()
        self.assertEqual(set(used), {"1", "2", "3", "4"})
        for n in used:  # a corrected record or a new name rule changes the text
            path = self.data / f"{n}.json"
            path.write_text(json.dumps(dict(json.loads(path.read_text("utf-8")),
                                            title="x", sub="y")), "utf-8")
        bh.main(["--days", "4", "--no-images", *self.args])
        self.assertEqual({k: self.used()[k] for k in used}, used)
        self.assertEqual(len(set(self.used().values())), 8)
        self.assertFalse(any("used_home" in line for line in self.said))

    def test_without_the_used_list_text_is_compared(self):
        bh.main(["--days", "4", "--no-images", *self.args])
        (self.root / "tools/used_home.json").unlink()
        bh.main(["--days", "4", "--no-images", *self.args])
        self.assertTrue(any("used_home.json" in line for line in self.said))
        seen = [json.loads(p.read_text("utf-8")) for p in self.data.iterdir()]
        self.assertEqual(len({(p["title"], p["sub"]) for p in seen}), 8)

    def test_sale_ids_stay_out_of_the_site(self):
        bh.main(["--days", "4", "--no-images", *self.args])
        text = "".join(p.read_text("utf-8") for p in self.data.iterdir())
        for key in self.used().values():
            self.assertNotIn(key, text)

    def test_offsets_do_not_follow_from_the_seed(self):
        circles = []
        for _ in range(2):
            bh.main(["--days", "3", "--no-images", *self.args])
            circles.append([json.loads((self.data / f"{n}.json").read_text("utf-8"))
                            for n in (1, 2, 3)])
            for path in [*self.data.iterdir(), self.root / "tools/used_home.json",
                         self.root / "data/manifest.json"]:
                path.unlink()
        one, two = circles
        self.assertEqual([p["sub"] for p in one], [p["sub"] for p in two])
        for a, b in zip(one, two):
            self.assertNotEqual(a["circle"], b["circle"])

    def test_lonely_buildings_are_left_out(self):
        with mock.patch.object(bh, "MIN_NEIGHBOURS", 100):
            with self.assertRaises(SystemExit):
                bh.main(["--days", "1", "--no-images", *self.args])

    def test_no_days_without_a_cluster_in_the_circle(self):
        with mock.patch.object(bh, "MIN_INSIDE", 100):
            with self.assertRaises(SystemExit) as stop:
                bh.main(["--days", "1", "--no-images", *self.args])
        self.assertIn("no sale left", str(stop.exception))
        self.assertFalse(self.data.exists())

    def zip_bytes(self, **options):
        path = self.root / "new.zip"
        write_zip(path, [SALE], [FLAT], [], **options)
        return path.read_bytes()

    def served(self, *files):
        """open_url that answers each link request, then the given files in turn."""
        files = list(files)

        def fetch(url):
            if url.startswith(bh.SALES_URL):
                return b'{"url": "https://x/file"}', {}
            body, name = files.pop(0) if len(files) > 1 else files[0]
            headers = Message()
            headers["Content-Disposition"] = f'attachment;filename="{name}"'
            return body, headers
        return mock.patch.object(bh, "open_url", side_effect=fetch)

    def test_bad_download_is_retried_and_never_cached(self):
        name = "ETN_SLO_2023_KPP_20261226.zip"
        page = (b"<html>", name)
        with self.served(page, (self.zip_bytes(year=2023), name)):
            self.assertEqual(bh.year_zip(2023, True).name, name)
        (self.root / "tools/cache" / name).unlink()
        with self.served(page), self.assertRaises(SystemExit) as stop:
            bh.year_zip(2023, True)
        self.assertIn("2023", str(stop.exception))
        self.assertNotIn("\n", str(stop.exception))
        self.assertEqual(list((self.root / "tools/cache").glob("*2023*")), [])

    def test_page_instead_of_link(self):
        with mock.patch.object(bh, "open_url", return_value=(b"<html>", {})):
            with self.assertRaises(SystemExit) as stop:
                bh.year_zip(2023, True)
        self.assertIn("2023", str(stop.exception))

    def test_current_year_may_be_missing(self):
        with self.served((b"", "missing-result-data")):
            bh.main(["--days", "2", "--no-images", *self.args,
                     "--today", "2027-01-05"])
        self.assertTrue(any("2027" in line for line in self.said))
        self.assertEqual(self.manifest()["games"]["home"]["days"], 2)

    def test_other_start_date_is_refused(self):
        bh.main(["--days", "2", "--no-images", *self.args])
        with self.assertRaises(SystemExit):
            bh.main(["--days", "2", "--no-images", *self.args,
                     "--start", "2027-01-01"])
        self.assertEqual(self.manifest()["start"], "2026-12-29")

    def test_failed_picture_takes_the_next_sale(self):
        refused = []

        def fetch(url):
            if not refused or url == refused[0]:
                refused.append(url)
                raise OSError("timeout")
            return JPEG, {}

        with mock.patch.object(bh, "open_url", side_effect=fetch):
            bh.main(["--days", "3", *self.args])
        self.assertEqual(len(refused), bh.TRIES)
        self.assertEqual(self.manifest()["games"]["home"]["days"], 3)
        for n in (1, 2, 3):
            self.assertTrue((self.root / f"img/home/{n}.jpg").exists())
            self.assertTrue((self.data / f"{n}.json").exists())

    def check_whole_days(self, days):
        self.assertEqual(self.manifest()["games"]["home"]["days"], days)
        names = {str(n) for n in range(1, days + 1)}
        self.assertEqual({p.stem for p in self.data.iterdir()}, names)
        self.assertEqual({p.stem for p in (self.root / "img/home").iterdir()}, names)

    def test_lost_service_keeps_finished_days(self):
        answers = [(JPEG, {}), (JPEG, {})]

        def fetch(url):
            if answers:
                return answers.pop()
            raise OSError("timeout")

        with mock.patch.object(bh, "open_url", side_effect=fetch):
            with self.assertRaises(SystemExit):
                bh.main(["--days", "4", *self.args])
        self.check_whole_days(2)
        with mock.patch.object(bh, "open_url", return_value=(JPEG, {})):
            bh.main(["--days", "2", *self.args])
        self.check_whole_days(4)

    def test_interrupted_run_keeps_finished_days(self):
        with mock.patch.object(bh, "open_url",
                               side_effect=[(JPEG, {}), KeyboardInterrupt]):
            with self.assertRaises(KeyboardInterrupt):
                bh.main(["--days", "4", *self.args])
        self.check_whole_days(1)

    def test_time_limit_stops_cleanly(self):
        with mock.patch.object(bh, "open_url", return_value=(JPEG, {})):
            with self.assertRaises(SystemExit):
                bh.main(["--days", "4", "--minutes", "0", *self.args])
        self.assertFalse(self.data.exists())

    def test_error_page_is_not_a_picture(self):
        with mock.patch.object(bh, "open_url",
                               return_value=(b"<?xml" + b" " * 20000, {})):
            self.assertIsNone(bh.picture((1.0, 2.0, 721.0, 302.0)))

    def test_too_few_sales_writes_nothing(self):
        with self.assertRaises(SystemExit):
            bh.main(["--days", "50", "--no-images", *self.args])
        self.assertFalse(self.data.exists() and any(self.data.iterdir()))


if __name__ == "__main__":
    unittest.main()
