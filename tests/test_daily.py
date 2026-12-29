import contextlib
import io
import json
import sys
import tempfile
import unittest
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import daily

START = date(2026, 12, 29)
DAY5 = date(2027, 1, 2)
DAY7 = date(2027, 1, 4)
MANIFEST = {"start": "2026-12-29", "url": "https://example.org/",
            "games": {"home": {"days": 400}, "food": {"days": 0},
                      "car": {"days": 0}}}


def ids(n):
    return [f"p{i}" for i in range(n)]


def closest_repeat(seq):
    last, closest = {}, len(seq)
    for i, x in enumerate(seq):
        if x in last:
            closest = min(closest, i - last[x])
        last[x] = i
    return closest


def puzzles(n):
    return {i: {"title": i, "sub": "č", "answer": 1.5, "decimals": 2,
                "label": "Cena v trgovini", "img": f"img/food/{i}.jpg",
                "credit": "vir", "creditUrl": None} for i in ids(n)}


class Schedule(unittest.TestCase):
    def test_each_id_once_per_cycle_and_apart(self):
        got = daily.schedule(ids(10), 1, 100, 1, [])
        self.assertEqual(Counter(got), {i: 10 for i in ids(10)})
        for c in range(10):
            self.assertEqual(set(got[c * 10:c * 10 + 10]), set(ids(10)))
        self.assertGreater(closest_repeat(got), 7)

    def test_seed(self):
        first = daily.schedule(ids(10), 1, 100, 1, [])
        self.assertEqual(first, daily.schedule(ids(10), 1, 100, 1, []))
        self.assertNotEqual(first, daily.schedule(ids(10), 1, 100, 2, []))

    def test_recent_ids_are_not_first(self):
        recent = ids(10)[:7]
        for seed in range(50):
            got = daily.schedule(ids(10), 8, 40, seed, recent)
            self.assertNotIn(got[0], recent)
            self.assertGreater(closest_repeat(recent + got), 7)

    def test_three_ids_and_one_id(self):
        for seed in range(20):
            self.assertGreater(
                closest_repeat(daily.schedule(ids(3), 1, 60, seed, [])), 2)
        self.assertEqual(daily.schedule(["a"], 3, 7, 1, ["a"]), ["a"] * 5)

    def test_a_later_start_continues_the_same_sequence(self):
        whole = daily.schedule(ids(25), 1, 200, 4, [])
        for first in (2, 24, 26, 27, 90):
            self.assertEqual(
                daily.schedule(ids(25), first, 200, 4, whole[:first - 1]),
                whole[first - 1:])

    def test_a_changed_list_keeps_the_distance(self):
        past = daily.schedule(ids(10), 1, 33, 1, [])
        for n in (8, 9, 15, 40):
            got = daily.schedule(ids(n), 34, 200, 1, past)
            self.assertGreater(closest_repeat(past[-7:] + got), 7)


class WriteDays(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.manifest = self.root / "data" / "manifest.json"
        self.manifest.parent.mkdir()
        self.manifest.write_text(json.dumps(MANIFEST), "utf-8")

    def write(self, puzzles_by_id, today):
        return daily.write_days("food", puzzles_by_id, self.root, today, 7, 20)

    def files(self):
        return {int(p.stem): p.read_bytes()
                for p in (self.root / "data" / "food").glob("*.json")}

    def games(self):
        return json.loads(self.manifest.read_text("utf-8"))["games"]

    def test_first_run(self):
        self.assertEqual(self.write(puzzles(25), DAY5), 735)
        files = self.files()
        self.assertEqual(sorted(files), list(range(1, 736)))
        self.assertEqual(self.games(), {"home": {"days": 400},
                                        "food": {"days": 735},
                                        "car": {"days": 0}})
        manifest = json.loads(self.manifest.read_text("utf-8"))
        self.assertEqual(manifest["url"], MANIFEST["url"])
        self.assertEqual(manifest["start"], MANIFEST["start"])
        for body in files.values():
            day = json.loads(body)
            self.assertEqual(list(day), ["title", "sub", "answer", "decimals",
                                         "label", "img", "credit",
                                         "creditUrl", "id"])
            self.assertEqual(day["title"], day["id"])
        self.assertIn("č".encode(), files[1])
        self.assertTrue(files[1].endswith(b"}\n"))

    def test_second_run_changes_nothing(self):
        self.write(puzzles(25), DAY5)
        paths = [self.manifest, *(self.root / "data" / "food").glob("*.json")]
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}
        self.write(puzzles(25), DAY5)
        self.assertEqual(
            before, {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths})

    def test_later_run_with_a_changed_price(self):
        self.write(puzzles(25), DAY5)
        before = self.files()
        changed = puzzles(25)
        target = json.loads(before[8])["id"]
        changed[target]["answer"] = 9.99
        self.assertEqual(self.write(changed, DAY7), 737)
        after = self.files()
        self.assertEqual(sorted(after), list(range(1, 738)))
        for day in range(1, 8):
            self.assertEqual(after[day], before[day])
        later = [d for d in map(json.loads, (after[n] for n in range(8, 738)))
                 if d["id"] == target]
        self.assertTrue(later)
        self.assertEqual({d["answer"] for d in later}, {9.99})

    def test_missing_past_days_are_filled(self):
        self.write(puzzles(25), DAY5)
        before = self.files()
        for n in (2, 4):
            (self.root / "data" / "food" / f"{n}.json").unlink()
        self.write(puzzles(25), DAY5)
        self.assertEqual(self.files(), before)

    def test_before_the_start_nothing_is_frozen(self):
        before_start = date(2026, 12, 1)
        self.assertEqual(self.write(puzzles(25), before_start), 731)
        changed = puzzles(25)
        for puzzle in changed.values():
            puzzle["answer"] = 2.5
        self.write(changed, before_start)
        self.assertEqual(
            {json.loads(b)["answer"] for b in self.files().values()}, {2.5})

    def test_an_interrupted_write_leaves_the_old_files(self):
        self.write(puzzles(25), DAY5)
        before = self.files(), self.manifest.read_bytes()
        changed = puzzles(30)
        with mock.patch.object(Path, "replace", side_effect=OSError("stop")):
            with self.assertRaises(OSError):
                self.write(changed, DAY5)
        self.assertEqual((self.files(), self.manifest.read_bytes()), before)

    def test_bad_manifest(self):
        for body, message in ((None, "No manifest"), ('{"games": {}}', "start"),
                              ('{"start": "soon"}', "start"), ("", "start")):
            if body is None:
                self.manifest.unlink()
            else:
                self.manifest.write_text(body, "utf-8")
            for count in (25, 3):
                with self.assertRaises(SystemExit) as stop:
                    self.write(puzzles(count), DAY5)
                self.assertIn(message, stop.exception.code)
                self.assertNotIn("\n", stop.exception.code)
            self.assertEqual(self.files(), {})

    def test_too_few_on_an_empty_folder(self):
        self.assertEqual(self.write(puzzles(19), DAY5), 0)
        self.assertEqual(self.files(), {})
        self.assertEqual(self.games()["food"], {"days": 0})

    def test_too_few_leaves_old_files(self):
        self.write(puzzles(25), DAY5)
        before = self.files()
        self.assertEqual(self.write(puzzles(19), DAY7), 0)
        self.assertEqual(self.files(), before)
        self.assertEqual(self.games()["food"], {"days": 0})


class Today(unittest.TestCase):
    def local(self, *parts):
        return daily.ljubljana_time(
            datetime(*parts, tzinfo=timezone.utc)).replace(tzinfo=None)

    def test_both_changeovers(self):
        for utc, local in (
                ((2027, 3, 28, 0, 59), (2027, 3, 28, 1, 59)),
                ((2027, 3, 28, 1, 0), (2027, 3, 28, 3, 0)),
                ((2027, 10, 31, 0, 59), (2027, 10, 31, 2, 59)),
                ((2027, 10, 31, 1, 0), (2027, 10, 31, 2, 0)),
                # March 2024 ends on its last Sunday.
                ((2024, 3, 31, 1, 0), (2024, 3, 31, 3, 0)),
                ((2024, 3, 30, 1, 0), (2024, 3, 30, 2, 0))):
            self.assertEqual(self.local(*utc), datetime(*local), utc)

    def test_midnight(self):
        for utc, day in (((2026, 12, 29, 22, 59), date(2026, 12, 29)),
                         ((2026, 12, 29, 23, 0), date(2026, 12, 30)),
                         ((2027, 7, 1, 21, 59), date(2027, 7, 1)),
                         ((2027, 7, 1, 22, 0), date(2027, 7, 2))):
            self.assertEqual(self.local(*utc).date(), day, utc)

    def test_default_of_today(self):
        clock = datetime(2030, 5, 6, 0, 30)
        with mock.patch.object(daily, "ljubljana_time", return_value=clock):
            self.assertEqual(daily.arguments("", []).today, date(2030, 5, 6))
            self.assertEqual(
                daily.arguments("", ["--today", "2027-01-02"]).today,
                date(2027, 1, 2))


class ReadRows(unittest.TestCase):
    def read(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "list.csv"
            path.write_text(text, "utf-8-sig", newline="")
            return daily.read_rows(path, ("id", "price"))

    def refused(self, text):
        with self.assertRaises(SystemExit) as stop, \
                contextlib.redirect_stdout(io.StringIO()):
            self.read(text)
        return stop.exception.code

    def test_commas_and_semicolons(self):
        want = [{"id": "a", "price": "1,19", "note": "x; y, z"}]
        self.assertEqual(
            self.read('id,price,note\r\na,"1,19","x; y, z"\r\n\r\n'), want)
        self.assertEqual(
            self.read('id;price;note\r\na;1,19;"x; y, z"\r\n'), want)

    def test_wrong_number_of_fields(self):
        head = 'id,price,note\na,1,"two\nlines"\n'
        self.assertIn("line 4: 4 fields", self.refused(head + "b,30,990,x\n"))
        self.assertIn("line 4: 2 fields", self.refused(head + "b,30\n"))

    def test_unclosed_quote(self):
        self.assertIn("line 3",
                      self.refused('id,price,note\na,1,x\nb,2,"y\nc,3,z\n'))

    def test_missing_columns(self):
        for text in ("id,cena\na,1\n", "id;cena\na;1\n", "id\tprice\n", ""):
            self.assertIn("missing columns", self.refused(text), text)
        self.assertIn("price", self.refused("id;cena\n"))


if __name__ == "__main__":
    unittest.main()
