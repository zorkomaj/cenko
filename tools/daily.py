"""What the list-based games share: reading a list, the schedule, the day files."""

import argparse
import csv
import json
import random
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HORIZON = 730
GAP = 7
# An id becomes a file name, so no separators and no leading dot.
SAFE_ID = re.compile(r"\w[\w.+-]*")


def schedule(ids, first_day, last_day, seed, recent):
    """One id per day from first_day to last_day.

    Cycles are tied to day numbers (cycle k holds days k*len+1 to (k+1)*len),
    each with its own shuffle. A later run that is given the earlier days as
    `recent` therefore carries on with the same sequence.
    """
    ids = sorted(ids)
    size = len(ids)
    gap = min(size - 1, GAP)
    history = list(recent)
    start = len(history)
    cycle = order = None
    for day in range(first_day, last_day + 1):
        number, position = divmod(day - 1, size)
        if number != cycle:
            cycle, order = number, list(ids)
            random.Random(f"{seed} {cycle}").shuffle(order)
        used = set(history[-position:]) if position else set()
        blocked = set(history[-gap:]) if gap else set()
        history.append(next(i for i in order
                            if i not in used and i not in blocked))
    return history[start:]


def ljubljana_time(now=None):
    """The wall clock in Slovenia, whatever zone this machine is set to.

    Worked out from UTC by the EU rule, as Windows has no zone data of its own:
    summer time runs from 01:00 UTC on the last Sunday of March to 01:00 UTC on
    the last Sunday of October.
    """
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)

    def change(month):
        end = datetime(now.year, month, 31, 1, tzinfo=timezone.utc)
        return end - timedelta(days=(end.weekday() + 1) % 7)

    summer = change(3) <= now < change(10)
    return now.astimezone(timezone(timedelta(hours=2 if summer else 1)))


def is_jpeg(path):
    if not path.is_file():
        return False
    with path.open("rb") as f:
        return f.read(2) == b"\xff\xd8"


def write_bytes(path, body):
    """Renamed into place, so a broken run leaves no half file behind."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(body)
    part.replace(path)


def write_json(path, value):
    """Writes the file unless it already holds exactly these bytes."""
    body = (json.dumps(value, ensure_ascii=False, indent=1) + "\n").encode()
    if path.exists() and path.read_bytes() == body:
        return
    write_bytes(path, body)


def read_manifest(path):
    """The manifest and its start date; stops with one line if either is bad."""
    try:
        manifest = json.loads(path.read_text("utf-8-sig"))
        return manifest, date.fromisoformat(manifest["start"])
    except FileNotFoundError:
        sys.exit(f"No manifest at {path}")
    except (KeyError, TypeError, ValueError):
        sys.exit(f"No usable 'start' date in {path}")


def write_days(game, puzzles_by_id, root, today, seed, minimum):
    """Writes the game's day files and its manifest entry.

    Days up to today's are only created when missing; before the start date no
    day has been played, so all are written. Returns the number of
    days written to the manifest: 0 when the list is shorter than `minimum`.
    """
    manifest_path = Path(root) / "data" / "manifest.json"
    manifest, start = read_manifest(manifest_path)
    last = 0
    if len(puzzles_by_id) >= minimum:
        played = max(0, (today - start).days + 1)
        last = max(1, played) + HORIZON
        folder = Path(root) / "data" / game
        ids = list(puzzles_by_id)

        def write(day, key):
            write_json(folder / f"{day}.json",
                       {**puzzles_by_id[key], "id": key})

        history = []
        for day in range(1, played + 1):
            path = folder / f"{day}.json"
            if path.exists():
                history.append(json.loads(path.read_text("utf-8")).get("id"))
            else:
                history += schedule(ids, day, day, seed, history)
                write(day, history[-1])
        for day, key in enumerate(
                schedule(ids, played + 1, last, seed, history), played + 1):
            write(day, key)
    manifest.setdefault("games", {}).setdefault(game, {})["days"] = last
    write_json(manifest_path, manifest)
    return last


def arguments(description, argv, images_option=False):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--today", type=date.fromisoformat,
                        help="default: today's date in Slovenia")
    parser.add_argument("--root", type=Path, default=ROOT)
    if images_option:
        parser.add_argument("--no-images", action="store_true",
                            help="do not download or require pictures")
    args = parser.parse_args(argv)
    args.today = args.today or ljubljana_time().date()
    return args


def read_rows(path, columns):
    """The list's rows by header name, every value stripped.

    Stops the script, before anything is written, when the header lacks one of
    `columns` or a row does not have the header's number of fields.
    """
    if not path.exists():
        sys.exit(f"No list at {path}")
    with path.open(encoding="utf-8-sig", newline="") as f:
        first = f.readline()

        def missing(delimiter):
            header = next(csv.reader([first], delimiter=delimiter), [])
            names = {name.strip() for name in header}
            return [name for name in columns if name not in names]

        # Excel set to Slovenian saves with semicolons.
        delimiter = min(",;", key=lambda d: len(missing(d)))
        if missing(delimiter):
            sys.exit(f"{path}: missing columns: "
                     f"{', '.join(missing(delimiter))}")
        f.seek(0)
        # Strict, so that an unclosed quote cannot swallow the rows after it.
        reader = csv.reader(f, delimiter=delimiter, strict=True)
        rows, line = [], 1
        try:
            header = [name.strip() for name in next(reader)]
            line = reader.line_num + 1
            for values in reader:
                if values and len(values) != len(header):
                    sys.exit(f"{path}, line {line}: {len(values)} fields, "
                             f"the header has {len(header)}")
                if values:
                    rows.append({name: value.strip()
                                 for name, value in zip(header, values)})
                line = reader.line_num + 1
        except csv.Error as error:
            sys.exit(f"{path}, line {line}: {error}")
    return rows


def collect(rows, build):
    """Puzzles by id, and (id, reason) for every row left out.

    `build(row)` returns (puzzle, None) or (None, reason). Of two rows with the
    same id only the first counts.
    """
    puzzles, skipped, seen = {}, [], set()
    for row in rows:
        key = row.get("id", "")
        if not SAFE_ID.fullmatch(key):
            skipped.append((key or "(no id)", "bad id"))
            continue
        if key in seen:
            skipped.append((key, "duplicate id"))
            continue
        seen.add(key)
        puzzle, reason = build(row)
        if puzzle:
            puzzles[key] = puzzle
        else:
            skipped.append((key, reason))
    return puzzles, skipped


def report(game, puzzles, skipped, days, minimum):
    print(f"{game}: {len(puzzles)} rows used, {len(skipped)} skipped")
    for key, reason in skipped:
        print(f"  {key}: {reason}")
    if days:
        print(f"{game}: days up to {days}")
    else:
        print(f"{game}: fewer than {minimum} usable rows, days set to 0")
