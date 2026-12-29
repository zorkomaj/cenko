"""Builds the daily property puzzles from the public record of property sales.

    py tools/build_home.py --days 400 --seed 20261229 --start 2026-12-29 --url <site>

Adds --days new days after the last existing one. Existing day files are never
changed.

The seed decides only which sales are used and in what order. How far the
picture and the circle are moved from the building is drawn from the system's
randomness and written nowhere, so it cannot be worked out from this repo.
"""

import argparse
import csv
import http.client
import io
import json
import math
import random
import re
import sys
import time
import urllib.request
import zipfile
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlencode

from daily import ljubljana_time, write_bytes, write_json

ROOT = Path(__file__).resolve().parent.parent

SALES_URL = ("https://ipi.eprostor.gov.si/jgp-service-api/display-views/groups/127/"
             "composite-products/321/file?filterParam=DRZAVA&filterValue=1&filterYear=")
MAP_URL = "https://ipi.eprostor.gov.si/wms-si-gurs-dts/wms?"
USER_AGENT = "cenko-build/1.0"
PAUSE = 0.3
TRIES = 20
# The map service answers within a second or not at all, so waiting is no use.
MAP_TIMEOUT = 2
FILE_TIMEOUT = 60
LOST_AFTER = 3  # sales in a row without a picture: the service is down
ZIP_NAME = re.compile(r"ETN_SLO_\d{4}_KPP_\d{8}\.zip")
ZIP_TRIES = 5
FIRST_YEAR = 2013  # the files for 2007 to 2012 exist but hold no rows
PICTURE_BYTES = (10_000, 150_000)

BOX_W, BOX_H = 720, 300
RADIUS = 110
MAX_OFFSET = 60
MIN_OFFSET = 15

FLAT_SHARE = 0.7
TOWN_SHARE = 0.15

PREPOSITIONS = {"pri", "na", "ob", "v", "pod", "nad", "pred", "za", "in"}
SMALL_WORDS = PREPOSITIONS | {
    "mesto", "trg", "vas", "selo", "sela", "naselje", "predmestje", "vrata",
    # inflected forms, as in "na Dravskem polju", "pod Šmarno goro"
    "mestu", "polju", "goricah", "dolini", "goro"}
ROMAN = {"i", "ii", "iii", "iv"}

# The record shortens some names and marks partial cadastral units with "DEL".
FULL_NAMES = (
    (" - DEL", ""),
    ("P. R. NA K.", "PRI RAVNAH NA KOROŠKEM"),
    ("SLOV. GORICAH", "SLOVENSKIH GORICAH"),
    ("SLOV. GOR.", "SLOVENSKIH GORICAH"),
    ("SAVINJ. ", "SAVINJSKI "),
    ("VEL. NEDELJI", "VELIKI NEDELJI"),
)
EXCEPTIONS = {"LOŠKA DOLINA": "Loška dolina"}

RULES = {
    "flat": {"market": {"1", "5"}, "area": (20, 200), "per_m2": (800, 9000)},
    "house": {"market": {"1", "2", "5"}, "area": (50, 400), "per_m2": (1000, 6000)},
}
MIN_PRICE = 30_000
MAX_LAND = 2500
MIN_BUILT = 1500
NEWER_HOUSE = (2000, 1300)  # built from this year on: at least this per m²
MIN_USABLE = 0.6  # of the full area; below it the usable area misleads

# Actual use: house, flat, flat in a two-flat house, or not recorded. Leaves
# out sheltered flats, ruins, holiday huts and the like.
DWELLINGS = {"1", "2", "47", ""}
UNFINISHED = {"nedokončan prostor", "ruševina"}

# A sale is used only when at least this many other houses or blocks of flats
# sold since FIRST_YEAR stand near it, so that the circle holds a cluster.
MIN_NEIGHBOURS = 8
NEAR = 150
SAME_BUILDING = 5
MIN_INSIDE = 6  # so many of them must be inside the circle itself

COLUMNS = {
    "POSLI": ("ID_POSLA", "VRSTA_KUPOPRODAJNEGA_POSLA", "DATUM_SKLENITVE_POGODBE",
              "POGODBENA_CENA_ODSKODNINA", "TRZNOST_POSLA"),
    "DELISTAVB": ("ID_POSLA", "SIFRA_KO", "IME_KO", "OBCINA", "STEVILKA_STAVBE",
                  "NASELJE", "VRSTA_DELA_STAVBE", "LETO_IZGRADNJE_DELA_STAVBE",
                  "STAVBA_JE_DOKONCANA", "EVIDENTIRANOST_DELA_STAVBE",
                  "PRODANI_DELEZ_DELA_STAVBE", "DEJANSKA_RABA_DELA_STAVBE",
                  "PROSTORI_DELA_STAVBE", "POVRSINA_DELA_STAVBE",
                  "UPORABNA_POVRSINA", "E_CENTROID", "N_CENTROID"),
    "ZEMLJISCA": ("ID_POSLA", "PRODANI_DELEZ_PARCELE", "POVRSINA_PARCELE"),
}
TABLE = re.compile(r"_KPP_(POSLI|DELISTAVB|ZEMLJISCA)_\d{8}\.csv$")


# Text

def nice_name(s):
    s = s.strip()
    for short, full in FULL_NAMES:
        s = s.replace(short, full)
    s = re.sub(r"^SV\. (?=ANA|EMA|TROJICA)", "SVETA ", s)
    s = re.sub(r"^SV\. ", "SVETI ", s)
    if s in EXCEPTIONS:
        return EXCEPTIONS[s]

    def word(found):
        w = found[0].lower()
        if found.start() and w in ROMAN:
            return w.upper()
        if found.start() and w in SMALL_WORDS:
            return w
        return w[0].upper() + w[1:]

    return re.sub(r"[^\W\d_]+", word, " ".join(s.split()))


def repeats(a, b):
    """Whether two place names are the same name, one in a longer form."""
    a, b = (re.split(r"[\s-]+", name.lower()) for name in (a, b))
    if a[:len(b)] == b or b[:len(a)] == a:
        return True

    def stem(words):
        cut = next((i for i, w in enumerate(words) if i and w in PREPOSITIONS), None)
        if cut:
            return words[:cut], True
        if len(words) > 1 and words[-1] in ("mesto", "naselje"):
            return words[:-1], False
        return words, False

    (a, a_tail), (b, b_tail) = stem(a), stem(b)
    return a == b and not (a_tail and b_tail)


def place_name(naselje, obcina, ko):
    town, municipality, district = map(nice_name, (naselje, obcina, ko))
    if town != municipality:
        if not repeats(town, municipality):
            return f"{town}, {municipality}"
        return municipality if municipality.startswith(town + " ") else town
    if district and not repeats(town, district):
        return f"{town}, {district}"
    return town


def thousands(n):
    return f"{n:,}".replace(",", ".")


def title_of(c):
    kind = "Stanovanje" if c["kind"] == "flat" else "Hiša"
    return f"{kind}, {c['area']} m²"


def sub_of(c):
    bits = [place_name(c["naselje"], c["obcina"], c["ko"]), f"zgrajeno {c['built']}"]
    if c["land"]:
        bits.append(f"parcela {thousands(c['land'])} m²")
    bits.append(f"prodano {c['sold']}")
    return " · ".join(bits)


def clues(title, sub):
    """What tells one puzzle from another: kind, area, place and year built."""
    return (title, *sub.split(" · ")[:2])


def clues_of(c):
    return clues(title_of(c), sub_of(c))


# Reading and filtering

def load_year(zip_path):
    """Returns sales by id, building parts by id, land by id, date of the data.

    Stops the script when a table or a column it needs is not there.
    """
    zip_path = Path(zip_path)
    tables = {}
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            found = TABLE.search(info.filename)
            if not found:
                continue
            with z.open(info) as raw:
                reader = csv.DictReader(io.TextIOWrapper(raw, "utf-8-sig", newline=""))
                missing = [name for name in COLUMNS[found[1]]
                           if name not in (reader.fieldnames or ())]
                if missing:
                    sys.exit(f"{zip_path.name}, {info.filename}: "
                             f"missing columns: {', '.join(missing)}")
                tables[found[1]] = list(reader)
    if COLUMNS.keys() - tables.keys():
        sys.exit(f"{zip_path.name}: missing tables: "
                 f"{', '.join(sorted(COLUMNS.keys() - tables.keys()))}")
    parts, land = {}, {}
    for rows, target in ((tables["DELISTAVB"], parts), (tables["ZEMLJISCA"], land)):
        for row in rows:
            target.setdefault(row["ID_POSLA"], []).append(row)
    stamp = re.search(r"_(\d{8})\.zip$", zip_path.name)[1]
    return ({row["ID_POSLA"]: row for row in tables["POSLI"]}, parts, land,
            datetime.strptime(stamp, "%Y%m%d").date())


def field(row, name):
    return (row.get(name) or "").strip()


def number(row, name):
    """The field as a finite float; ValueError when blank or not a number."""
    value = float(field(row, name).replace(",", "."))
    if not math.isfinite(value):
        raise ValueError(name)
    return value


def whole(value):
    return int(value + 0.5)


def years_before(day, years):
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def candidate(sale, parts, land, today):
    """One sale as a dict, or None when a rule excludes it.

    Raises ValueError when a needed value is blank or unreadable.
    """
    if field(sale, "VRSTA_KUPOPRODAJNEGA_POSLA") != "1":
        return None
    signed = datetime.strptime(field(sale, "DATUM_SKLENITVE_POGODBE"),
                               "%d.%m.%Y").date()
    if not years_before(today, 2) <= signed <= today:
        return None

    kinds = [field(p, "VRSTA_DELA_STAVBE") for p in parts]
    if kinds == ["2"] and not land:
        kind, main = "flat", parts[0]
    elif kinds == ["1"]:
        kind, main = "house", parts[0]
    else:
        return None
    rules = RULES[kind]
    if field(sale, "TRZNOST_POSLA") not in rules["market"]:
        return None

    shares = ([field(p, "PRODANI_DELEZ_DELA_STAVBE") for p in parts]
              + [field(p, "PRODANI_DELEZ_PARCELE") for p in land])
    if not set(shares) <= {"1/1", "1"}:
        return None
    if (field(main, "STAVBA_JE_DOKONCANA") != "1"
            or field(main, "EVIDENTIRANOST_DELA_STAVBE") != "1"):
        return None
    rooms = {room.strip() for room in field(main, "PROSTORI_DELA_STAVBE").split("|")}
    if (field(main, "DEJANSKA_RABA_DELA_STAVBE").split(" - ")[0] not in DWELLINGS
            or rooms & UNFINISHED):
        return None

    price = number(sale, "POGODBENA_CENA_ODSKODNINA")
    area = number(main, "UPORABNA_POVRSINA")
    built = int(field(main, "LETO_IZGRADNJE_DELA_STAVBE"))
    floor = rules["per_m2"][0]
    if kind == "house" and built >= NEWER_HOUSE[0]:
        floor = NEWER_HOUSE[1]
    ground = sum(number(p, "POVRSINA_PARCELE") for p in land)
    if not (price >= MIN_PRICE
            and rules["area"][0] <= area <= rules["area"][1]
            and area >= MIN_USABLE * number(main, "POVRSINA_DELA_STAVBE")
            and floor <= price / area <= rules["per_m2"][1]
            and MIN_BUILT <= built <= signed.year
            and ground <= MAX_LAND):
        return None

    town, municipality = field(main, "NASELJE"), field(main, "OBCINA")
    if not town or not municipality:
        return None
    return {"id": field(sale, "ID_POSLA"),
            "confirmed": field(sale, "TRZNOST_POSLA") == "1",
            "kind": kind, "price": whole(price), "area": whole(area),
            "built": built, "sold": signed.year, "obcina": municipality,
            "naselje": town, "ko": field(main, "IME_KO"),
            "e": number(main, "E_CENTROID"), "n": number(main, "N_CENTROID"),
            "land": whole(ground)}


def candidates(posli, parts, land, today):
    found = []
    for key, sale in posli.items():
        try:
            c = candidate(sale, parts.get(key, []), land.get(key, []), today)
        except ValueError:
            continue
        if c:
            found.append(c)
    return found


# How built-up a place is

def add_buildings(places, parts):
    """Adds the position of every house and block of flats among the parts.

    Keyed by building number, so that one measured again is not counted twice.
    """
    for row in (row for rows in parts.values() for row in rows):
        if field(row, "VRSTA_DELA_STAVBE") in ("1", "2"):
            try:
                spot = number(row, "E_CENTROID"), number(row, "N_CENTROID")
            except ValueError:
                continue
            building = field(row, "STEVILKA_STAVBE")
            places[(field(row, "SIFRA_KO"), building) if building else spot] = spot


def make_grid(spots):
    grid = {}
    for e, n in set(spots):
        grid.setdefault((e // NEAR, n // NEAR), []).append((e, n))
    return grid


def buildings(grid, centre, radius, sold):
    """How many known buildings other than the sold one are inside a circle.

    The radius may not be larger than NEAR, the size of a grid cell.
    """
    column, row = centre[0] // NEAR, centre[1] // NEAR
    return sum(math.dist(centre, spot) <= radius
               and math.dist(sold, spot) > SAME_BUILDING
               for i in (-1, 0, 1) for j in (-1, 0, 1)
               for spot in grid.get((column + i, row + j), ()))


def neighbours(grid, e, n):
    """How many other known buildings stand within NEAR metres."""
    return buildings(grid, (e, n), NEAR, (e, n))


# Choosing

def town_cap(count):
    return max(1, int(count * TOWN_SHARE))


def spread(chosen, before):
    """Reorders so that no municipality follows itself."""
    left = list(chosen)
    counts = Counter(c["obcina"] for c in left)
    out = []
    while left:
        town, most = counts.most_common(1)[0]
        if most * 2 > len(left) and town != before:
            i = next(i for i, c in enumerate(left) if c["obcina"] == town)
        else:
            i = next((i for i, c in enumerate(left) if c["obcina"] != before), 0)
        c = left.pop(i)
        before = c["obcina"]
        counts[before] -= 1
        out.append(c)
    return out


def shuffled(cands, seed):
    pool = sorted(cands, key=lambda c: (c["price"], c["area"], c["built"], c["e"], c["n"]))
    random.Random(seed).shuffle(pool)
    return pool


def select(cands, count, seed, taken, before=None):
    """Picks count sales, those confirmed as market sales first.

    taken holds the ids of used sales; before is the municipality of the day
    preceding the new ones.
    """
    seen, towns, chosen = set(), Counter(), []
    cap = town_cap(count)
    pool = [c for c in shuffled(cands, seed) if c["id"] not in taken]
    pool.sort(key=lambda c: not c["confirmed"])

    def pick(limit, kind=None):
        for c in pool:
            if limit <= 0:
                return
            if (kind in (None, c["kind"]) and towns[c["obcina"]] < cap
                    and clues_of(c) not in seen):
                seen.add(clues_of(c))
                towns[c["obcina"]] += 1
                chosen.append(c)
                limit -= 1

    flats = whole(count * FLAT_SHARE)
    pick(flats, "flat")
    pick(count - flats, "house")
    pick(count - len(chosen))
    random.Random(f"{seed} order").shuffle(chosen)
    return spread(chosen, before)


def replacement(cands, picked, i, seed, taken, before):
    """A sale that can stand in for picked[i] without breaking the rules."""
    others = picked[:i] + picked[i + 1:]
    used = taken | {c["id"] for c in others}
    seen = {clues_of(c) for c in others}
    towns = Counter(c["obcina"] for c in others)
    near = {picked[i - 1]["obcina"] if i else before}
    if i + 1 < len(picked):
        near.add(picked[i + 1]["obcina"])
    usable = [c for c in shuffled(cands, f"{seed} spare")
              if c["id"] not in used and clues_of(c) not in seen
              and c["obcina"] not in near
              and towns[c["obcina"]] < town_cap(len(picked))]
    return min(usable, default=None,
               key=lambda c: (c["kind"] != picked[i]["kind"], not c["confirmed"]))


def shortfalls(picked, before):
    """One line for each selection rule that the picked sales do not meet."""
    lines = []
    flats = sum(c["kind"] == "flat" for c in picked)
    if flats != whole(len(picked) * FLAT_SHARE):
        lines.append(f"{flats} flats and {len(picked) - flats} houses "
                     f"instead of {FLAT_SHARE:.0%} flats")
    towns = [before] + [c["obcina"] for c in picked]
    equal = sum(a == b for a, b in zip(towns, towns[1:]))
    if equal:
        lines.append(f"{equal} days have the municipality of the day before")
    return lines


# Picture and puzzle

def offset(rng):
    """A random step between MIN_OFFSET and MAX_OFFSET metres long."""
    while True:
        x, y = (rng.uniform(-MAX_OFFSET, MAX_OFFSET) for _ in range(2))
        if MIN_OFFSET <= math.hypot(x, y) <= MAX_OFFSET:
            return x, y


def frame(e, n, rng, grid=None):
    """The box to photograph and the circle on it, neither centred on e, n.

    With a grid the circle must hold MIN_INSIDE other known buildings; None
    when no such circle is found.
    """
    for _ in range(500):
        px, py = offset(rng)
        cx, cy = offset(rng)
        if (abs(cy - py) + RADIUS < BOX_H / 2
                and (grid is None or buildings(
                    grid, (e + cx, n + cy), RADIUS, (e, n)) >= MIN_INSIDE)):
            break
    else:
        return None
    west, south = e + px - BOX_W / 2, n + py - BOX_H / 2
    circle = {"x": round(0.5 + (cx - px) / BOX_W, 4),
              "y": round(0.5 - (cy - py) / BOX_H, 4),
              "r": round(RADIUS / BOX_W, 4)}
    return (west, south, west + BOX_W, south + BOX_H), circle


def puzzle(c, day, data_date, circle):
    return {
        "title": title_of(c),
        "sub": sub_of(c),
        "answer": c["price"], "decimals": 0, "label": "Prodano za",
        "img": f"img/home/{day}.jpg",
        "credit": "Geodetska uprava Republike Slovenije, Evidenca trga nepremičnin "
                  "in ortofoto, stanje "
                  f"{data_date.day}. {data_date.month}. {data_date.year}",
        "creditUrl": None,
        "circle": circle,
    }


# Network

def open_url(url):
    if not url.startswith("https://"):
        raise ValueError("not an https address")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    timeout = MAP_TIMEOUT if url.startswith(MAP_URL) else FILE_TIMEOUT
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(), response.headers


def fetch(url):
    """open_url with a pause before every try."""
    for attempt in range(TRIES):
        time.sleep(PAUSE)
        try:
            return open_url(url)
        except (OSError, http.client.HTTPException) as error:
            problem = error
    raise OSError(f"no answer after {TRIES} tries: {problem}")


def download_year(year):
    """File name and content of the year's zip; None when there is none yet."""
    link = json.loads(open_url(f"{SALES_URL}{year}")[0])
    if not isinstance(link, dict) or not isinstance(link.get("url"), str):
        raise ValueError("no download address in the answer")
    time.sleep(PAUSE)
    body, headers = open_url(link["url"])
    name = headers.get_filename() or ""
    if name == "missing-result-data":
        return None
    if not ZIP_NAME.fullmatch(name) or f"_{year}_" not in name:
        raise ValueError(f"unexpected file name {name!r}")
    if not zipfile.is_zipfile(io.BytesIO(body)):
        raise ValueError(f"{name} is not a zip file")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        tables = {found[1] for found in map(TABLE.search, z.namelist()) if found}
        if tables != COLUMNS.keys() or z.testzip():
            raise ValueError(f"{name} is damaged or lacks a table")
    return name, body


def year_zip(year, fresh):
    """Path of the year's file, or None when the service has none.

    A kept copy is used if it is from today or, unless fresh, of any age.
    """
    cache = ROOT / "tools" / "cache"
    for path in sorted(cache.glob(f"ETN_SLO_{year}_KPP_*.zip"), reverse=True):
        if not fresh or date.fromtimestamp(path.stat().st_mtime) == date.today():
            return path
    for _ in range(ZIP_TRIES):
        time.sleep(PAUSE)
        try:
            found = download_year(year)
        except (OSError, http.client.HTTPException, zipfile.BadZipFile,
                ValueError) as error:
            problem = " ".join(str(error).split())
            continue
        if not found:
            return None
        write_bytes(cache / found[0], found[1])
        return cache / found[0]
    sys.exit(f"Sales of {year}: no usable file after {ZIP_TRIES} tries: {problem}")


def load_sales(today):
    """Sales of the last 24 months, date of the data, grid of known buildings."""
    posli, parts, land, dates, places = {}, {}, {}, [], {}
    recent = years_before(today, 2).year
    for year in range(min(FIRST_YEAR, recent), today.year + 1):
        path = year_zip(year, fresh=year >= recent)
        if not path:
            if year != today.year:
                sys.exit(f"The service has no sales file for {year}.")
            print(f"No sales file for {year} yet, going on without it.")
            continue
        year_posli, year_parts, year_land, stamp = load_year(path)
        add_buildings(places, year_parts)
        if year >= recent:
            posli |= year_posli
            parts |= year_parts
            land |= year_land
            dates.append(stamp)
    return posli, parts, land, min(dates), make_grid(places.values())


def picture(bbox):
    """JPEG bytes, or None when the service has no usable picture."""
    query = urlencode({
        "SERVICE": "WMS", "VERSION": "1.1.1", "REQUEST": "GetMap",
        "LAYERS": "SI.GURS.ZPDZ:DOF025", "STYLES": "", "SRS": "EPSG:3794",
        "BBOX": ",".join(f"{v:.2f}" for v in bbox),
        "WIDTH": BOX_W, "HEIGHT": BOX_H, "FORMAT": "image/jpeg"}, safe=",/")
    try:
        body, _ = fetch(MAP_URL + query)
    except OSError as error:
        print(f"  no picture: {error}")
        return None
    if (not body.startswith(b"\xff\xd8\xff")
            or not PICTURE_BYTES[0] <= len(body) <= PICTURE_BYTES[1]):
        print(f"  unusable picture: {len(body)} bytes")
        return None
    return body


# Command

def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, required=True, 
                        help="how many days to add after those that exist")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--today", type=date.fromisoformat,
                        help="default: today's date in Slovenia")
    parser.add_argument("--minutes", type=float, default=math.inf,
                        help="stop adding days after this long")
    parser.add_argument("--no-images", action="store_true")
    args = parser.parse_args(argv)
    args.today = args.today or ljubljana_time().date()
    return args


def main(argv=None):
    args = arguments(argv)
    manifest_path = ROOT / "data" / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text("utf-8"))
        if manifest.get("start", str(args.start)) != str(args.start):
            sys.exit(f"The site already starts on {manifest['start']}; "
                     "another start would move every played day.")

    data_dir = ROOT / "data" / "home"
    days = {int(p.stem): json.loads(p.read_text("utf-8"))
            for p in data_dir.glob("*.json") if p.stem.isdigit()}
    last = max(days, default=0)

    # Ids of used sales by day. Not published: an id leads to the exact address.
    used_path = ROOT / "tools" / "used_home.json"
    used = {}
    if used_path.exists():
        used = {int(day): key for day, key
                in json.loads(used_path.read_text("utf-8")).items()
                if int(day) in days}
    if days.keys() - used.keys():
        print(f"{used_path.name} lacks {len(days.keys() - used.keys())} days; "
              "their sales are recognised by the displayed text only.")
    taken = set(used.values())

    posli, parts, land, data_date, grid = load_sales(args.today)
    cands = candidates(posli, parts, land, args.today)
    cands = [c for c in cands
             if neighbours(grid, c["e"], c["n"]) >= MIN_NEIGHBOURS]
    kinds = Counter(c["kind"] for c in cands)
    print(f"Candidates: {kinds['flat']} flats, {kinds['house']} houses")

    before = None
    if last in used:
        before = next((field(p, "OBCINA") for p in parts.get(used[last], [])), None)
    elif last:
        before = next((c["obcina"] for c in cands if clues_of(c) == clues(
            days[last]["title"], days[last]["sub"])), None)
    if last and not before:
        print(f"The municipality of day {last} is not known; "
              f"day {last + 1} may repeat it.")
    shown = {clues(p["title"], p["sub"]) for p in days.values()}
    cands = [c for c in cands if clues_of(c) not in shown]
    picked = select(cands, args.days, args.seed, taken, before)
    if len(picked) < args.days:
        sys.exit(f"Only {len(picked)} usable sales for {args.days} days.")

    games = {name: {"days": 0} for name in ("home", "food", "car")}
    games |= manifest.get("games", {})
    deadline = time.monotonic() + args.minutes * 60
    stopped = None
    lost = done = 0
    offsets = random.SystemRandom()
    # Each day is complete, manifest included, before the next one starts.
    while done < len(picked):
        if time.monotonic() >= deadline:
            stopped = "time is up"
            break
        c, day = picked[done], last + 1 + done
        framed = frame(c["e"], c["n"], offsets, grid)
        body = picture(framed[0]) if framed and not args.no_images else None
        if not framed or not (body or args.no_images):
            lost += bool(framed)
            if lost == LOST_AFTER:
                stopped = "the map service does not answer"
                break
            taken.add(c["id"])
            spare = replacement(cands, picked, done, args.seed, taken, before)
            if not spare:
                stopped = "no sale left"
                break
            picked[done] = spare
            continue
        if body:
            write_bytes(ROOT / "img" / "home" / f"{day}.jpg", body)
        lost = 0
        used[day] = c["id"]
        write_json(used_path, used)
        write_json(data_dir / f"{day}.json", puzzle(c, day, data_date, framed[1]))
        games["home"] = {"days": day}
        write_json(manifest_path,
                   {"start": str(args.start), "url": args.url, "games": games})
        done += 1
        if done % 20 == 0:
            print(f"{done} of {len(picked)}", flush=True)

    picked = picked[:done]
    for line in shortfalls(picked, before):
        print(f"Warning: {line}.")
    print(f"Confirmed as market sales: {sum(c['confirmed'] for c in picked)}")
    print("Most common:", ", ".join(
        f"{nice_name(t)} {k}"
        for t, k in Counter(c["obcina"] for c in picked).most_common(5)))
    if stopped:
        sys.exit(f"Added {done} of {args.days} days: {stopped}.")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
