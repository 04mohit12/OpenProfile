"""Make synthetic business CSV files with planted mistakes, and record the truth.

The files are used to judge data quality checks: which planted mistakes a check
finds, which it misses, and what it reports that is not a mistake.

INDEPENDENT ON PURPOSE: this script was written without looking at the checks it
judges (their code, design or thresholds). Do not tune it to make a check pass.

    python tools/make_check_data.py --out DIR [--seed 1] [--files claims,freight] [--scale 1.0]

or, from Python:  truth = make(out_dir, seed=1, files=None, scale=1.0)

Kinds of mistake ("check"):
    negative      a number that can never be negative is negative
    shape         a code that breaks the house format of its column
    date_order    a later date that is before the earlier one
    code_name     a code that carries a name (city, category...) that is not its own
    dummy_number  a phone / id / account made of filler digits (0000000000)

truth.json, written next to the CSV files:
    {"seed": 1, "files": {"claims.csv": {
        "rows": 3021,
        "planted":   [{"check", "column", "other", "rows", "how"}],
        "also_fair": [{"check", "column", "other", "rows", "how"}],
        "clean":     [{"check", "column", "other", "why"}]}}}

    planted    real mistakes. "rows" is counted on the final rows, duplicates included.
    also_fair  the same wrong cells seen through another column or pair. Reporting
               one is not a false alarm; not reporting it is not a miss.
    clean      deliberate look-alikes. Reporting one is a false alarm, and so is
               reporting anything that is in neither "planted" nor "also_fair".
    column / other   date_order: the later / the earlier date column.
                     code_name: the name column / the code column.
                     Other checks: the column / null.

Noise that is never counted as one of the five mistakes: empty cells, "N/A" and "-"
(both mean "missing"), spaces around text, mixed case in free text, repeated rows.

How it works: every file is first built correct. A copy ("twin") is kept, mistakes are
planted in the rows, and the truth is worked out by comparing the rows with the twin.
All names, numbers and addresses are invented. Same seed, same bytes.
"""

import argparse
import csv
import json
import random
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

MISSING = {"", "N/A", "-"}

FIRST = ("Ada Bram Cleo Dario Elin Farid Greta Hugo Ines Jonas Kavi Lena Milo Nadia Otto Petra Quinn Rosa "
         "Samir Tessa Umar Vera Wade Xenia Yusuf Zora Anil Bea Cyrus Dana").split()
LAST = ("Abbott Barlow Castellan Dunmore Eastlake Farrow Grieves Hartnell Ibbotson Jessop Kestrel Lindqvist "
        "Marchetti Norcross Okonjo Pellworth Quillfeather Rasmus Santori Thackeray Underhay Vantongeren "
        "Wexcombe Yarrow Zeller Ashdown Birkin Crowhurst Delacourt Emsley").split()
FIRM_A = ("Alder Beacon Cobalt Dovetail Ember Fathom Granite Harbour Ironwood Juniper Kingfisher Lantern "
          "Meridian Northgate Orchard Pinnacle Quarry Redwood Saffron Tidewater Umber Verity Westbrook Zephyr").split()
FIRM_B = "Analytics Bakery Chemicals Dairy Electrics Foods Glass Homes Instruments Joinery Labs Metals".split()
FIRM_C = ["Ltd", "LLC", "Group", "& Sons", "PLC", "GmbH"]
TOWNS = ("Ashford Barnsley Carlisle Dorchester Exeter Falmouth Grantham Hereford Ipswich Kendal Lincoln Matlock "
         "Newbury Oakham Penrith Ripon Salisbury Taunton Ulverston Warwick Yeovil Buxton Chester Durham Ely "
         "Frome Guildford Harrogate Keswick Ludlow Malvern Norwich Oxford Poole Reading Stafford Truro "
         "Wells York Bath").split()
BLOCK_LETTERS = "ABCDEFGHJKLMNPRSTUVWXYZ"


# ---------------------------------------------------------------- small makers

def digits(rng, n, first="0123456789"):
    """A random number as text; never one digit repeated."""
    while True:
        text = rng.choice(first) + "".join(rng.choices("0123456789", k=n - 1))
        if n < 4 or len(set(text)) > 1:
            return text


def letters(rng, n):
    return "".join(rng.choices(BLOCK_LETTERS, k=n))


def person(rng):
    return f"{rng.choice(FIRST)} {rng.choice(LAST)}"


def firm(rng):
    return f"{rng.choice(FIRM_A)} {rng.choice(FIRM_B)} {rng.choice(FIRM_C)}"


def distinct(rng, n, make_one):
    """n different values, in a stable order."""
    seen = {}
    while len(seen) < n:
        seen[make_one(rng)] = True
    return list(seen)


def money(rng, middle, spread=0.6):
    return max(0.01, round(middle * rng.lognormvariate(0, spread), 2))


def day(rng, start, span):
    return start + timedelta(days=rng.randrange(span))


def plus(d, days):
    return d + timedelta(days=days)


def at(rng, d, first=7, last=19):
    """A working-hours moment on day d."""
    return datetime(d.year, d.month, d.day, rng.randint(first, last), rng.randrange(60))


def later(rng, moment, low, high):
    """A moment low..high minutes after another one."""
    return moment + timedelta(minutes=rng.randint(low, high))


class Skewed:
    """Pick items unevenly: the first ones are the popular ones."""

    def __init__(self, items, power=0.9):
        self.items = list(items)
        total, self.cum = 0.0, []
        for i in range(len(self.items)):
            total += 1 / (i + 1) ** power
            self.cum.append(total)

    def pick(self, rng):
        return rng.choices(self.items, cum_weights=self.cum)[0]


def mostly(rng, usual, options, p):
    return usual if rng.random() < p else rng.choice(options)


def us_phone(rng):
    return f"({digits(rng, 3, '23456789')}) {digits(rng, 3, '23456789')}-{digits(rng, 4)}"


def world_phone(rng):
    """Phones of several countries, each in its own way of writing."""
    kind = rng.choices(range(5), weights=[45, 20, 15, 12, 8])[0]
    if kind == 0:
        return f"+44 7{digits(rng, 3)} {digits(rng, 6)}"
    if kind == 1:
        return f"+1 {digits(rng, 3, '23456789')}-{digits(rng, 3, '23456789')}-{digits(rng, 4)}"
    if kind == 2:
        return f"+49 1{digits(rng, 2)} {digits(rng, 7)}"
    if kind == 3:
        return f"+33 6 {digits(rng, 2)} {digits(rng, 2)} {digits(rng, 2)} {digits(rng, 2)}"
    return f"+353 8{digits(rng, 1)} {digits(rng, 3)} {digits(rng, 4)}"


def uk_postcode(rng):
    area = rng.choice(["B", "M", "LS", "EX", "NR", "SW", "E", "YO", "CB"])
    return f"{area}{rng.randint(1, 28)} {rng.randint(1, 9)}{letters(rng, 2)}"


def note(rng, phrases, p=0.35):
    """Free text people typed: any case, some numbers, mostly empty."""
    if rng.random() > p:
        return None
    text = rng.choice(phrases)
    if rng.random() < 0.3:
        text += f", ref {rng.randint(10, 99999)}"
    if rng.random() < 0.2:
        text += ". " + rng.choice(phrases)
    return rng.choice([text, text, text.lower(), text.upper(), text.capitalize()])


# ---------------------------------------------------------------- ways to break a code

def drop_zero(rng, v):
    """Excel ate the leading zero(s)."""
    return str(int(v)) if v.isdigit() and v[0] == "0" else re.sub(r"(?<!\d)0", "", v, count=1)


def drop_sep(rng, v):
    return re.sub(r"[-/ ]", "", v, count=1)


def other_sep(rng, v):
    return re.sub(r"[-/ ]", rng.choice(["_", ".", "--"]), v, count=1)


def letter_o(rng, v):
    spots = [i for i, ch in enumerate(v) if ch in "01"]
    if not spots:
        return None
    i = rng.choice(spots)
    return v[:i] + {"0": "O", "1": "I"}[v[i]] + v[i + 1:]


def extra_char(rng, v):
    i = rng.choice([i for i, ch in enumerate(v) if ch.isdigit()])
    return rng.choice([v[:i] + v[i] + v[i:], v + rng.choice(["X", ".", "*", "?"])])


def lost_digit(rng, v):
    i = rng.choice([i for i, ch in enumerate(v) if ch.isdigit()])
    return v[:i] + v[i + 1:]


def short_prefix(rng, v):
    return v[1:] if v[:2].isalpha() else None


def scientific(rng, v):
    return f"{int(v):.5E}" if v.isdigit() else None


BREAKS = {
    "zero": (drop_zero, "leading zero lost"), "sep": (drop_sep, "separator missing"),
    "othersep": (other_sep, "wrong separator"), "o": (letter_o, "letter O or I typed for 0 or 1"),
    "extra": (extra_char, "extra character"), "lost": (lost_digit, "one digit missing"),
    "prefix": (short_prefix, "prefix too short"), "sci": (scientific, "turned into scientific notation"),
}


def pattern(v):
    return re.sub(r"[a-z]", "a", re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", v)))


# ---------------------------------------------------------------- one file

class Sheet:
    """The correct rows of one file, what may go wrong in it, and its look-alikes."""

    def __init__(self, rng, kinds):
        self.rng = rng
        self.kinds = kinds          # column -> t text, i integer, 1/2/4 decimals, or a date format
        self.rows = []
        self.may = []               # mistakes that can be planted: (check, column, other, options)
        self.clean = []
        self.spaced = []            # text columns that get stray spaces

    # --- what a domain says about its file
    def can(self, check, column, other=None, **options):
        self.may.append((check, column, other, options))

    def fine(self, check, column, other, why):
        self.clean.append({"check": check, "column": column, "other": other, "why": why})

    def blank(self, column, rate, marks=()):
        """Empty some cells; with marks, some of them get a placeholder instead."""
        for row in self.rows:
            if self.rng.random() < rate:
                row[column] = self.rng.choice(marks) if marks and self.rng.random() < 0.5 else None

    # --- helpers
    def dates(self):
        return [c for c, kind in self.kinds.items() if kind[0] == "%"]

    def text(self, column, value):
        kind = self.kinds[column]
        if value is None:
            return ""
        if kind[0] == "%":
            return value.strftime(kind)
        return f"{value:.{kind}f}" if kind in "124" else str(value)


def bare(value):
    """The cell without stray spaces; None when missing."""
    if isinstance(value, str):
        value = value.strip()
        return None if value in MISSING else value
    return value


def reversed_dates(row, column, other):
    """True when the later date is before the earlier one (by day if one has no time)."""
    b, a = row[column], row[other]
    if a is None or b is None:
        return False
    if isinstance(a, datetime) != isinstance(b, datetime):
        a, b = (x.date() if isinstance(x, datetime) else x for x in (a, b))
    return b < a


def how_many(rng, n):
    """Rows to spoil: from a couple in the whole file to several percent."""
    kind = rng.random()
    if kind < 0.25:
        return rng.randint(2, 6)
    low, high = (0.002, 0.01) if kind < 0.55 else (0.01, 0.03) if kind < 0.85 else (0.03, 0.07)
    return max(2, round(n * rng.uniform(low, high)))


class Planter:
    """Spoils cells of the rows and remembers which."""

    def __init__(self, sheet):
        self.s, self.rng, self.rows = sheet, sheet.rng, sheet.rows
        self.touched = set()        # (row number, column)
        self.how = {}               # (check, column, other) -> text

    def spots(self, *columns):
        """Row numbers, in random order, where these cells are filled and still correct."""
        found = [i for i, row in enumerate(self.rows)
                 if all(bare(row[c]) is not None and (i, c) not in self.touched for c in columns)]
        self.rng.shuffle(found)
        return found

    def put(self, i, column, value):
        self.rows[i][column] = value
        self.touched.add((i, column))

    def negative(self, column, other, options):
        ways = self.rng.choice([["sign"], ["sign"], ["-1"], ["-999"], ["refund"], ["sign", "-1"]])
        spots = [i for i in self.spots(column) if self.rows[i][column] > 0]
        for i in spots[:how_many(self.rng, len(spots))]:
            value, way = self.rows[i][column], self.rng.choice(ways)
            if way == "refund":
                part = value * self.rng.choice([1, 0.5, 0.25])
                new = -max(1, round(part)) if isinstance(value, int) else -max(0.01, round(part, 2))
            else:
                new = -value if way == "sign" else int(way)
            self.put(i, column, new)
        names = {"sign": "minus sign typed by mistake", "-1": "-1 used for missing",
                 "-999": "-999 used for missing", "refund": "refund or reversal entered in the wrong column"}
        return " / ".join(names[w] for w in ways)

    def shape(self, column, other, options):
        legal = {pattern(bare(r[column])) for r in self.rows if bare(r[column]) is not None}
        breaks = dict(BREAKS)
        if "old" in options:
            breaks["old"] = (options["old"], "a few codes in the old format")
        names = options["breaks"] + (["old"] if "old" in options else [])
        chosen = self.rng.sample(names, min(len(names), self.rng.choice([1, 1, 2, 3])))
        spots = self.spots(column)
        # An old format on many rows would look like a second legal format, so keep it rare.
        rare = max(2, len(spots) // 100)
        wanted = how_many(self.rng, len(spots))
        used = Counter()
        for i in spots:
            if sum(used.values()) >= wanted:
                break
            name = self.rng.choice(chosen)
            if name == "old" and used["old"] >= rare:
                if chosen == ["old"]:
                    break
                continue
            new = breaks[name][0](self.rng, self.rows[i][column])
            if new and pattern(new) not in legal:
                self.put(i, column, new)
                used[name] += 1
        return " / ".join(breaks[n][1] for n in sorted(used))

    def date_order(self, column, other, options):
        ways = self.rng.sample(["swap", "year", "daymonth", "early"], self.rng.choice([1, 1, 2, 3]))
        spots = self.spots(column, other)
        wanted, used = how_many(self.rng, len(spots)), Counter()
        for i in spots:
            if sum(used.values()) >= wanted:
                break
            way = self.rng.choice(ways)
            new = self.misdate(way, self.rows[i][other], self.rows[i][column])
            if new and reversed_dates({"a": new[0], "b": new[1]}, "b", "a"):
                for name, value in zip((other, column), new):
                    if value != self.rows[i][name]:
                        self.put(i, name, value)
                used[way] += 1
        names = {"swap": "the two dates swapped", "year": "wrong year typed",
                 "daymonth": "day and month mixed up", "early": "end date 1 to 3 days too early"}
        return " / ".join(names[w] for w in sorted(used))

    def misdate(self, way, a, b):
        """The (earlier, later) pair after one slip, or None if it cannot be made."""
        rng = self.rng
        try:
            if way == "swap":
                return b, a
            if way == "early":
                return a, a - timedelta(days=rng.randint(1, 3))
            if way == "year":
                if rng.random() < 0.3:
                    return a.replace(year=a.year + rng.choice([1, 10])), b
                return a, b.replace(year=b.year - rng.choice([1, 1, 1, 10]))
            if rng.random() < 0.5:
                return a.replace(month=a.day, day=a.month), b
            return a, b.replace(month=b.day, day=b.month)
        except ValueError:          # 29 February, or no such month
            return None

    def code_name(self, column, other, options):
        ways = [w for w in ("typo", "other", "short", "odd") if w in options["ways"]]
        ways = self.rng.sample(ways, min(len(ways), self.rng.choice([1, 1, 2, 3])))
        spots = self.spots(column, other)
        size = Counter(self.rows[i][other] for i in spots)
        # The right name must stay clearly the usual one, or nobody could tell which is wrong.
        room = {code: (count - 1) // 3 for code, count in size.items()}
        names = [self.rows[i][column] for i in spots]
        legal = {n.lower() for n in names}
        wanted, used = how_many(self.rng, len(spots)), Counter()
        for i in spots:
            if sum(used.values()) >= wanted:
                break
            code, right, way = self.rows[i][other], self.rows[i][column], self.rng.choice(ways)
            if room[code] < 1:
                continue
            if way == "other":
                new = self.rng.choice(names)
            elif way == "odd":
                new = self.rng.choice(options["odd"])
            elif way == "short":
                new = right.rsplit(" ", 1)[0]
            else:
                new = misspell(self.rng, right)
            if new == right or (way in ("typo", "short") and new.lower() in legal):
                continue
            self.put(i, column, new)
            room[code] -= 1
            used[way] += 1
        texts = {"typo": "name misspelt", "other": "name of another code", "short": "name cut short",
                 "odd": "a different name altogether"}
        return " / ".join(texts[w] for w in sorted(used))

    def dummy_number(self, column, other, options):
        fillers = self.rng.sample(["0", "9", "1", "123"], self.rng.choice([1, 1, 2, 3]))
        spots = self.spots(column)
        plain = options.get("plain") and self.rng.random() < 0.4     # typed without punctuation
        for i in spots[:how_many(self.rng, len(spots))]:
            value, filler = self.rows[i][column], self.rng.choice(fillers)
            count = sum(ch.isdigit() for ch in value)
            run = iter("1234567890123456789012345"[:count] if filler == "123" else filler * count)
            new = "".join(next(run) if ch.isdigit() else ch for ch in value)
            self.put(i, column, re.sub(r"\D", "", new) if plain else new)
        shown = ", ".join("1234567890..." if f == "123" else f * 6 + "..." for f in sorted(fillers))
        return "filler digits " + shown


def misspell(rng, name):
    """One slip of the fingers inside a word."""
    spots = [i for i in range(1, len(name) - 1) if name[i].isalpha() and name[i + 1].isalpha()]
    if not spots:
        return name
    i = rng.choice(spots)
    return rng.choice([name[:i] + name[i + 1] + name[i] + name[i + 2:], name[:i] + name[i + 1:],
                       name[:i] + name[i] + name[i:]])


# ---------------------------------------------------------------- truth

def one_name_each(codes, names):
    """Does every code have exactly one name? Two lists of bare cells; missing ones do not count."""
    seen = {}
    for code, name in zip(codes, names):
        if code is not None and name is not None and seen.setdefault(code, name) != name:
            return False
    return True


def odd_ones(codes, names):
    """Rows that differ from the usual name of their code. Two lists of bare cells."""
    groups = {}
    for code, name in zip(codes, names):
        if code is not None and name is not None:
            groups.setdefault(code, Counter())[name] += 1
    return sum(sum(c.values()) - max(c.values()) for c in groups.values())


def is_filler(value):
    d = re.sub(r"\D+", "", value) if isinstance(value, str) else str(abs(value))
    return len(d) >= 5 and (len(set(d)) == 1 or "1234567890123456789012345".startswith(d))


def count_wrong(rows, twin, check, column, other):
    """Rows of the final data that are wrong for one planted mistake."""
    pairs = list(zip(rows, twin))
    if check == "negative":
        return sum(1 for r, t in pairs if r[column] is not None and r[column] < 0 <= t[column])
    if check == "date_order":
        return sum(1 for r in rows if reversed_dates(r, column, other))
    if check == "dummy_number":
        return sum(1 for r, t in pairs if bare(r[column]) != bare(t[column]) and is_filler(r[column]))
    return sum(1 for r, t in pairs if bare(r[column]) != bare(t[column]))


def knock_ons(sheet, rows, twin, planted):
    """The planted cells seen through other columns or pairs."""
    found = []
    done = {(p["check"], p["column"], p["other"]) for p in planted}

    def add(check, column, other, count, how):
        if (check, column, other) not in done:
            found.append({"check": check, "column": column, "other": other, "rows": count, "how": how})

    changed = {c for r, t in zip(rows, twin) for c in sheet.kinds if r[c] != t[c] and bare(r[c]) != bare(t[c])}

    # Date pairs that were in order in every row before the mistakes.
    names = sheet.dates()
    for b in names:
        for a in names:
            if a != b and (a in changed or b in changed) and not any(reversed_dates(r, b, a) for r in twin):
                count = sum(1 for r in rows if reversed_dates(r, b, a))
                if count:
                    add("date_order", b, a, count, "same wrong dates as a planted pair")

    # Code -> name pairs that were exact before the mistakes.
    right = {c: [bare(r[c]) for r in twin] for c in sheet.kinds}
    now = {c: [bare(r[c]) for r in rows] if c in changed else right[c] for c in sheet.kinds}
    values = {c: Counter(v for v in right[c] if v is not None) for c in sheet.kinds}
    codes = [c for c in sheet.kinds if sheet.kinds[c] not in "124"
             and 1 < len(values[c]) <= sum(values[c].values()) / 2]
    for a in codes:
        for b in sheet.kinds:
            if a == b or len(values[b]) < 2 or not (a in changed or b in changed):
                continue
            if one_name_each(right[a], right[b]) and not one_name_each(now[a], now[b]):
                add("code_name", b, a, odd_ones(now[a], now[b]), "same wrong cells as another planted mistake")

    for p in planted:
        column = p["column"]
        if p["check"] == "dummy_number":
            legal = {pattern(v) for v in values[column]}
            count = sum(1 for r in rows if bare(r[column]) and is_filler(r[column])
                        and pattern(bare(r[column])) not in legal)
            if count:
                add("shape", column, None, count, "filler numbers typed without the usual punctuation")
        if p["check"] == "negative" and "999" in p["how"]:
            count = sum(1 for r in rows if r[column] == -999)
            add("dummy_number", column, None, count, "-999 is a filler number too")
    return found


def finish(sheet, path):
    """Plant mistakes, add the last noise, write the CSV, return the truth of the file."""
    rng, rows = sheet.rng, sheet.rows
    check_twin(sheet)
    twin = [dict(r) for r in rows]
    planter = Planter(sheet)

    chosen = []
    if rng.random() >= 0.08:        # now and then a file has no mistakes at all
        p = rng.choice([0.3, 0.5, 0.75])
        chosen = [m for m in sheet.may if rng.random() < p] or [rng.choice(sheet.may)]
    # One kind of mistake per column, and names last: they look at what the codes have become.
    order = ["shape", "dummy_number", "negative", "date_order", "code_name"]
    chosen.sort(key=lambda m: order.index(m[0]))
    used, plan = set(), []
    for check, column, other, options in chosen:
        if check in ("shape", "dummy_number", "negative"):
            if column in used:
                continue
            used.add(column)
        if check == "code_name" and ("dummy_number", other) in {p[:2] for p in plan}:
            continue        # people who share a filler card number would blur which names are wrong
        plan.append((check, column, other, getattr(planter, check)(column, other, options)))

    # Repeated rows, right after the original or at the end of the file.
    repeats = rng.sample(range(len(rows)), int(len(rows) * rng.choice([0, 0.002, 0.005, 0.015])))
    late = {i for i in repeats if rng.random() < 0.5}
    numbers = []
    for i in range(len(rows)):
        numbers += [i, i] if i in repeats and i not in late else [i]
    numbers += sorted(late)
    rows, twin = [dict(rows[i]) for i in numbers], [twin[i] for i in numbers]

    for column in sheet.spaced:
        rate = rng.choice([0, 0.005, 0.02])
        for row in rows:
            if row[column] and rng.random() < rate:
                row[column] = rng.choice([" {}", "{} ", "{}  "]).format(row[column])

    planted = []
    for check, column, other, how in plan:
        count = count_wrong(rows, twin, check, column, other)
        if count:
            planted.append({"check": check, "column": column, "other": other, "rows": count, "how": how})
    also = knock_ons(sheet, rows, twin, planted)
    fair = {(x["check"], x["column"], x["other"]) for x in planted + also}
    clean = [c for c in sheet.clean if (c["check"], c["column"], c["other"]) not in fair]

    with open(path, "w", encoding="utf-8", newline="") as f:
        out = csv.writer(f)
        out.writerow(sheet.kinds)
        out.writerows([sheet.text(c, row[c]) for c in sheet.kinds] for row in rows)
    return {"rows": len(rows), "planted": planted, "also_fair": also, "clean": clean}


def check_twin(sheet):
    """The data must be right before anything is planted; a failure here is a bug in a domain.

    Running numbers and amounts reach 11111 or 12345 by themselves: those are declared clean here.
    """
    rows = sheet.rows
    assert all(list(r) == list(sheet.kinds) for r in rows), "columns differ from the declared ones"
    declared = {(c["check"], c["column"]) for c in sheet.clean}
    for column, kind in sheet.kinds.items():
        if kind in "i124" and ("negative", column) not in declared:
            assert not any(r[column] is not None and r[column] < 0 for r in rows), f"{column}: undeclared negatives"
        if kind in "ti" and ("dummy_number", column) not in declared:
            if any(is_filler(r[column]) for r in rows if r[column]):
                sheet.fine("dummy_number", column, None, "a real value that happens to look like 11111 or 12345")
    # Any other two dates that are usually in order, but not by rule.
    declared = {(c["check"], c["column"], c["other"]) for c in sheet.clean}
    for b in sheet.dates():
        for a in sheet.dates():
            if a != b and ("date_order", b, a) not in declared:
                filled = [r for r in rows if r[a] is not None and r[b] is not None]
                if 0 < sum(1 for r in filled if reversed_dates(r, b, a)) <= len(filled) / 4:
                    sheet.fine("date_order", b, a, "usually in this order, but no rule ties the two dates")
    for check, column, other, options in sheet.may:
        if check == "shape":
            found = {pattern(r[column]) for r in rows if bare(r[column]) is not None}
            assert len(found) == 1, f"{column}: more than one format {found}"
        if check == "date_order":
            assert not any(reversed_dates(r, column, other) for r in rows), f"{column} before {other}"
        if check == "code_name":
            assert one_name_each(*([bare(r[c]) for r in rows] for c in (other, column))), f"{other} has more than one {column}"


# ---------------------------------------------------------------- the business domains

NAME_WAYS = ["typo", "other", "short", "odd"]


def claims(rng, n):
    s = Sheet(rng, {
        "claim_id": "i", "claim_ref": "t", "policy_no": "t", "product_code": "t", "product_name": "t",
        "branch_code": "t", "branch_city": "t", "policy_start": "%Y-%m-%d", "policy_end": "%Y-%m-%d",
        "loss_date": "%Y-%m-%d", "reported_date": "%Y-%m-%d", "last_contact_date": "%Y-%m-%d",
        "settled_date": "%Y-%m-%d", "claimant_name": "t", "claimant_birth_date": "%Y-%m-%d",
        "second_driver_birth_date": "%Y-%m-%d", "claimant_phone": "t", "claimant_tax_id": "t",
        "contact_email": "t", "claimed_amount": "2", "excess_amount": "2", "paid_amount": "2",
        "reserve_movement": "2", "payment_method": "t", "claim_status": "t", "handler_notes": "t"})
    products = Skewed([("MTR01", "Motor Comprehensive"), ("MTR02", "Motor Third Party"), ("HOM01", "Home Buildings"),
                       ("HOM02", "Home Contents"), ("TRV01", "Travel Single Trip"), ("PET01", "Pet Cover"),
                       ("GAD01", "Gadget Cover")])
    methods = ["Bank transfer", "Cheque", "Card refund", "Repairer paid"]
    branches = Skewed([(f"B{i:03d}", rng.choice(TOWNS), rng.choice(methods[:2])) for i in range(1, 61)], 0.7)
    first = 110250
    for i in range(n):
        code, product = products.pick(rng)
        branch, city, usual = branches.pick(rng)
        start = day(rng, date(2022, 1, 1), 800)
        loss = day(rng, start, 364)
        reported = plus(loss, int(rng.expovariate(1 / 9)))
        settled = plus(reported, rng.randint(3, 160))
        claimed = money(rng, 1400, 0.9)
        name = person(rng)
        s.rows.append({
            "claim_id": first + i, "claim_ref": f"C-{9300 + i}", "policy_no": f"PL-{rng.randint(1200, 989999):07d}",
            "product_code": code, "product_name": product, "branch_code": branch, "branch_city": city,
            "policy_start": start, "policy_end": plus(start, 365), "loss_date": loss, "reported_date": reported,
            "last_contact_date": plus(settled, rng.choice([1, 4, 12]) if rng.random() < 0.09 else -rng.randint(0, 3)),
            "settled_date": settled, "claimant_name": name,
            "claimant_birth_date": day(rng, date(1945, 1, 1), 21000),
            "second_driver_birth_date": day(rng, date(1945, 1, 1), 21000) if rng.random() < 0.3 else None,
            "claimant_phone": us_phone(rng), "claimant_tax_id": f"9{digits(rng, 2)}-{digits(rng, 2)}-{digits(rng, 4)}",
            "contact_email": f"{name.lower().replace(' ', '.')}{rng.randint(1, 99)}@example.com",
            "claimed_amount": claimed, "excess_amount": rng.choice([0.0, 100.0, 250.0, 250.0, 500.0]),
            "paid_amount": round(claimed * rng.uniform(0.3, 1), 2),
            "reserve_movement": 0.0 if rng.random() < 0.6 else money(rng, 300) * (-1 if rng.random() < 0.12 else 1),
            "payment_method": mostly(rng, usual, methods, 0.93),
            "claim_status": rng.choices(["Closed", "Open", "Reopened", "Declined"], [80, 12, 3, 5])[0],
            "handler_notes": note(rng, ["Photos received", "Awaiting police report", "Called claimant, no answer",
                                        "Engineer booked 2 visits", "Third party disputes fault"])})
        if s.rows[-1]["claim_status"] == "Open":
            s.rows[-1].update(settled_date=None, paid_amount=None, payment_method=None)
    s.blank("claimant_phone", 0.05, ["N/A", "-"])
    s.blank("claimant_tax_id", 0.15)
    s.blank("contact_email", 0.2)
    s.blank("last_contact_date", 0.1)
    s.spaced = ["claimant_name", "handler_notes", "product_name"]
    s.can("shape", "policy_no", breaks=["zero", "sep", "o", "extra", "lost", "prefix"],
          old=lambda r, v: "P" + v[-5:] + "/" + r.choice("AB"))
    s.can("dummy_number", "claimant_phone", plain=True)
    s.can("dummy_number", "claimant_tax_id")
    s.can("negative", "claimed_amount")
    s.can("negative", "paid_amount")
    s.can("date_order", "reported_date", "loss_date")
    s.can("date_order", "settled_date", "reported_date")
    s.can("date_order", "policy_end", "policy_start")
    s.can("code_name", "product_name", "product_code", ways=NAME_WAYS, odd=["Legacy Motor", "Boat Cover"])
    s.can("code_name", "branch_city", "branch_code", ways=["typo", "other", "odd"], odd=["Head Office", "Swindon"])
    s.fine("negative", "reserve_movement", None, "reserves go up and, less often, down")
    s.fine("shape", "claim_ref", None, "a running number that grew from 4 to 5 digits")
    s.fine("shape", "claimant_phone", None, "N/A and - mean missing; every real phone has one format")
    s.fine("date_order", "settled_date", "last_contact_date", "contact is often, not always, before settlement")
    s.fine("date_order", "second_driver_birth_date", "claimant_birth_date", "birth dates of two people")
    s.fine("code_name", "payment_method", "branch_code", "a branch has a usual payment method, not a fixed one")
    s.fine("dummy_number", "claim_id", None, "a running number that passes 111111")
    return s


def freight(rng, n):
    stamp = "%m/%d/%Y %H:%M"
    s = Sheet(rng, {
        "ShipmentId": "t", "BookingRef": "t", "CarrierCode": "t", "CarrierName": "t", "ContainerNo": "t",
        "SealNo": "t", "OriginPort": "t", "OriginPortName": "t", "DestPort": "t", "DestPortName": "t",
        "DestCountry": "t", "BookedAt": stamp, "PickedUpAt": stamp, "DepartedAt": stamp, "EstimatedArrival": stamp,
        "CustomsClearedAt": stamp, "ArrivedAt": stamp, "DeliveredAt": stamp, "CustomerCode": "t", "DeliveryCity": "t",
        "ConsigneePhone": "t", "Pieces": "i", "GrossWeightKg": "1", "DeclaredValue": "2", "FreightCost": "2",
        "FuelAdjustment": "2", "ReeferTempC": "1", "Commodity": "t", "DamagedPieces": "i", "Remarks": "t"})
    ports = [("GBFXT", "Felixstowe", "United Kingdom"), ("GBSOU", "Southampton", "United Kingdom"),
             ("NLRTM", "Rotterdam", "Netherlands"), ("DEHAM", "Hamburg", "Germany"), ("BEANR", "Antwerp", "Belgium"),
             ("USNYC", "New York", "United States"), ("USLAX", "Los Angeles", "United States"),
             ("USSAV", "Savannah", "United States"), ("CNSHA", "Shanghai", "China"), ("CNNGB", "Ningbo", "China"),
             ("SGSIN", "Singapore", "Singapore"), ("INNSA", "Nhava Sheva", "India"), ("INMUN", "Mundra", "India"),
             ("AEJEA", "Jebel Ali", "United Arab Emirates"), ("ESVLC", "Valencia", "Spain"),
             ("ESALG", "Algeciras", "Spain"), ("ITGOA", "Genoa", "Italy"), ("JPYOK", "Yokohama", "Japan"),
             ("KRPUS", "Busan", "South Korea"), ("BRSSZ", "Santos", "Brazil"), ("ZADUR", "Durban", "South Africa"),
             ("AUMEL", "Melbourne", "Australia"), ("CAVAN", "Vancouver", "Canada"), ("MXZLO", "Manzanillo", "Mexico")]
    rng.shuffle(ports)
    origins, dests = Skewed(ports, 1.0), Skewed(rng.sample(ports, len(ports)), 0.8)
    carriers = Skewed([("BLUW", "Bluewake Lines"), ("NORD", "Nordhavn Shipping"), ("PACF", "Pacifica Container"),
                       ("ORIO", "Orion Freight"), ("TERN", "Tern Ocean"), ("GULF", "Gulfstar Marine"),
                       ("KITE", "Kite Logistics"), ("ANCH", "Anchorline"), ("DELT", "Delta Feeder")])
    customers = Skewed([(f"CU{i:04d}", rng.choice(TOWNS)) for i in range(1, 301)], 0.6)
    goods = Skewed(["Machine parts", "Garments", "Frozen fish", "Furniture", "Fresh fruit", "Tyres", "Toys", "Paper"])
    for i in range(n):
        carrier, carrier_name = carriers.pick(rng)
        origin, dest = origins.pick(rng), dests.pick(rng)
        while dest is origin:
            dest = dests.pick(rng)
        customer, home = customers.pick(rng)
        cargo = goods.pick(rng)
        cold = {"Frozen fish": -18.0, "Fresh fruit": 3.0}.get(cargo)
        booked = at(rng, day(rng, date(2023, 2, 1), 600))
        picked = later(rng, booked, 600, 12000)
        departed = later(rng, picked, 700, 9000)
        arrived = later(rng, departed, 4000, 50000)
        # Many brokers clear customs while the ship is still at sea.
        cleared = later(rng, arrived, -4000, -100) if rng.random() < 0.13 else later(rng, arrived, 60, 5000)
        pieces = rng.randint(1, 60)
        booking = (digits(rng, 9, "123456789") if carrier in ("BLUW", "PACF")
                   else f"{carrier[:2]}-{digits(rng, 5)}-{rng.choice('XYZ')}" if carrier in ("NORD", "ORIO")
                   else f"{letters(rng, 3)}{digits(rng, 7)}")
        s.rows.append({
            "ShipmentId": f"SHP{4100 + i:07d}", "BookingRef": booking, "CarrierCode": carrier,
            "CarrierName": carrier_name, "ContainerNo": f"{carrier[:3]}U {digits(rng, 6)}-{digits(rng, 1)}",
            "SealNo": f"{rng.randint(2000, 9899999):08d}", "OriginPort": origin[0], "OriginPortName": origin[1],
            "DestPort": dest[0], "DestPortName": dest[1], "DestCountry": dest[2], "BookedAt": booked,
            "PickedUpAt": picked, "DepartedAt": departed,
            "EstimatedArrival": later(rng, arrived, -4000, 9000), "CustomsClearedAt": cleared, "ArrivedAt": arrived,
            "DeliveredAt": later(rng, max(arrived, cleared), 120, 8000), "CustomerCode": customer,
            "DeliveryCity": mostly(rng, home, TOWNS, 0.94), "ConsigneePhone": world_phone(rng), "Pieces": pieces,
            "GrossWeightKg": round(pieces * rng.uniform(20, 400), 1), "DeclaredValue": money(rng, 18000, 0.8),
            "FreightCost": money(rng, 2100, 0.4), "FuelAdjustment": round(rng.gauss(45, 28), 2),
            "ReeferTempC": None if cold is None else round(cold + rng.gauss(0, 0.8), 1), "Commodity": cargo,
            "DamagedPieces": rng.randint(1, 4) if rng.random() < 0.02 else 0,
            "Remarks": note(rng, ["Handle with care", "Customer wants AM slot", "2 pallets re-wrapped", "gate 14",
                                  "Driver waited 3 hrs"], 0.2)})
        if rng.random() < 0.04:                     # still on the way
            s.rows[-1].update(DeliveredAt=None, CustomsClearedAt=None)
    s.blank("SealNo", 0.08, ["N/A"])
    s.blank("ConsigneePhone", 0.12, ["-"])
    s.blank("DeclaredValue", 0.03)
    s.spaced = ["DeliveryCity", "CarrierName", "Remarks"]
    s.can("shape", "ShipmentId", breaks=["zero", "o", "extra", "prefix"], old=lambda r, v: "S-" + v[-5:])
    s.can("shape", "ContainerNo", breaks=["sep", "o", "lost", "prefix", "othersep"])
    s.can("shape", "SealNo", breaks=["zero", "o", "extra"])
    s.can("dummy_number", "SealNo")
    s.can("dummy_number", "ConsigneePhone")
    s.can("negative", "GrossWeightKg")
    s.can("negative", "DeclaredValue")
    s.can("negative", "Pieces")
    s.can("date_order", "ArrivedAt", "DepartedAt")
    s.can("date_order", "DeliveredAt", "ArrivedAt")
    s.can("date_order", "PickedUpAt", "BookedAt")
    s.can("code_name", "CarrierName", "CarrierCode", ways=NAME_WAYS, odd=["Bluewater Ltd", "Orient Cargo"])
    s.can("code_name", "DestPortName", "DestPort", ways=["typo", "other", "odd"], odd=["Inland Depot"])
    s.can("code_name", "DestCountry", "DestPort", ways=["other"])
    s.fine("negative", "ReeferTempC", None, "frozen cargo travels below zero")
    s.fine("negative", "FuelAdjustment", None, "a surcharge that is sometimes a rebate")
    s.fine("shape", "BookingRef", None, "each carrier has its own reference format")
    s.fine("shape", "ConsigneePhone", None, "phones of several countries")
    s.fine("date_order", "CustomsClearedAt", "ArrivedAt", "customs may be cleared before the ship arrives")
    s.fine("date_order", "ArrivedAt", "EstimatedArrival", "an estimate: ships come early or late")
    s.fine("code_name", "DeliveryCity", "CustomerCode", "customers have a usual city, and other sites")
    s.fine("code_name", "Commodity", "CustomerCode", "customers ship several goods")
    s.fine("dummy_number", "DamagedPieces", None, "a quantity that is nearly always zero")
    return s


def library(rng, n):
    d = "%d/%m/%Y"
    s = Sheet(rng, {
        "Loan No": "i", "Card Number": "t", "Member Name": "t", "Member Phone": "t", "Reader Type": "t",
        "Birth Date": d, "Joined On": d, "Card Expires": d, "Item Barcode": "t", "Title": "t", "ISBN": "t",
        "Shelf Mark": "t", "Branch Code": "t", "Branch": "t", "Collected At": "t", "Borrowed On": d, "Due On": d,
        "Returned On": d, "Last Event Attended": d, "Renewals": "i", "Days Left At Return": "i", "Fine Charged": "2",
        "Account Balance": "2", "Notes": "t"})
    branches = [("CEN", "Central Library"), ("NTH", "Northfield"), ("RIV", "Riverside Reading Room"),
                ("OLD", "Old Mill Library"), ("HIL", "Hillcrest"), ("MOB", "Mobile Library")]
    pick_branch = Skewed(branches, 1.1)
    adjectives = "Silent Hidden Broken Golden Distant Crooked Paper Winter Velvet Hollow Burning Quiet".split()
    nouns = "Harbour Orchard Clockmaker Letters Kingdom Garden Lighthouse Atlas River Cartographer Bridge Fox".split()
    titles = distinct(rng, 420, lambda r: r.choice(["The {a} {b}", "{a} {b}", "A {a} {b}", "{b} of the {a} {c}"])
                      .format(a=r.choice(adjectives), b=r.choice(nouns), c=r.choice(nouns)))
    items = Skewed([(f"3{digits(rng, 4)}-{digits(rng, 6)}-{digits(rng, 3)}", t,
                     f"{digits(rng, 9)}{rng.choice('0123456789X')}" if rng.random() < 0.18
                     else f"978-{digits(rng, 1)}-{digits(rng, 4)}-{digits(rng, 4)}-{digits(rng, 1)}",
                     rng.choice([f"{rng.randint(100, 999)}", f"{rng.randint(100, 999)}.{rng.randint(1, 999)}"])
                     + " " + letters(rng, 3)) for t in titles], 0.7)
    members = Skewed([(digits(rng, 10, "2"), person(rng), f"07{digits(rng, 3)} {digits(rng, 6)}",
                       rng.choice(["Adult", "Adult", "Adult", "Junior", "Student"]),
                       day(rng, date(1940, 1, 1), 25000), day(rng, date(2012, 1, 1), 3600))
                      for _ in range(max(30, n * 2 // 5))], 0.5)
    for i in range(n):
        card, name, phone, kind, born, joined = members.pick(rng)
        barcode, title, isbn, shelf = items.pick(rng)
        code, branch = pick_branch.pick(rng)
        out = day(rng, date(2022, 3, 1), 900)
        due = plus(out, 21)
        back = plus(due, rng.randint(1, 60) if rng.random() < 0.14 else -rng.randint(0, 20))
        late = max(0, (back - due).days)
        s.rows.append({
            "Loan No": 8800 + i, "Card Number": card, "Member Name": name, "Member Phone": phone, "Reader Type": kind,
            "Birth Date": born, "Joined On": joined, "Card Expires": max(out, plus(back, rng.randint(-15, 900))),
            "Item Barcode": barcode, "Title": title, "ISBN": isbn, "Shelf Mark": shelf, "Branch Code": code,
            "Branch": branch, "Collected At": mostly(rng, branch, [b[1] for b in branches], 0.92),
            "Borrowed On": out, "Due On": due, "Returned On": back,
            "Last Event Attended": day(rng, date(2021, 6, 1), 1300) if rng.random() < 0.25 else None,
            "Renewals": rng.choices([0, 1, 2, 3], [70, 20, 7, 3])[0], "Days Left At Return": (due - back).days,
            "Fine Charged": round(late * 0.15, 2),
            "Account Balance": -money(rng, 3) if rng.random() < 0.05 else round(rng.choice([0, 0, 0, 5, 10]) * 1.0, 2),
            "Notes": note(rng, ["Cover torn", "Water damage p. 34", "Asked for large print", "Reminder sent x2"], 0.15)})
        if rng.random() < 0.06:                     # still on loan
            s.rows[-1].update({"Returned On": None, "Days Left At Return": None})
    s.blank("ISBN", 0.04, ["N/A", "-"])
    s.blank("Member Phone", 0.1)
    s.spaced = ["Title", "Notes", "Collected At"]
    s.can("shape", "Item Barcode", breaks=["sep", "o", "extra", "lost", "othersep"], old=lambda r, v: "B" + v[-6:])
    s.can("dummy_number", "Card Number")
    s.can("dummy_number", "Member Phone", plain=True)
    s.can("negative", "Renewals")
    s.can("negative", "Fine Charged")
    s.can("date_order", "Returned On", "Borrowed On")
    s.can("date_order", "Due On", "Borrowed On")
    s.can("date_order", "Borrowed On", "Joined On")
    s.can("code_name", "Title", "Item Barcode", ways=["typo", "other", "short"])
    s.can("code_name", "Branch", "Branch Code", ways=NAME_WAYS, odd=["Town Hall", "Southside"])
    s.can("code_name", "Member Name", "Card Number", ways=["typo", "other"])
    s.fine("negative", "Account Balance", None, "a balance: a few members owe money")
    s.fine("negative", "Days Left At Return", None, "negative means returned late")
    s.fine("shape", "ISBN", None, "old 10-character and new 13-digit ISBNs are both valid")
    s.fine("shape", "Shelf Mark", None, "shelf marks have any number of decimals")
    s.fine("date_order", "Due On", "Returned On", "most books come back in time, some late")
    s.fine("date_order", "Card Expires", "Returned On", "a card can expire while a book is out")
    s.fine("date_order", "Last Event Attended", "Joined On", "events are open to people who are not members yet")
    s.fine("code_name", "Collected At", "Branch Code", "books are mostly collected at their own branch")
    return s


def meters(rng, n):
    d = "%Y%m%d"
    s = Sheet(rng, {
        "RDG_ID": "i", "MTR_NO": "t", "MPAN": "t", "SITE_CD": "t", "SITE_TOWN": "t", "POSTCD": "t", "LAT": "4",
        "LON": "4", "REGION_CD": "t", "REGION_NM": "t", "TARIFF_CD": "t", "TARIFF_DESC": "t", "PREV_RDG_DT": d,
        "CURR_RDG_DT": d, "BILL_DT": d, "CONTRACT_END_DT": d, "LAST_INSP_DT": d, "PREV_RDG": "i", "CURR_RDG": "i",
        "USAGE_KWH": "i", "NET_EXPORT_KWH": "i", "VOLT_DEV_PCT": "2", "STAND_CHG": "2", "BAL_AMT": "2",
        "RDR_ID": "i", "FAULT_CD": "t", "PAY_METH": "t", "RDR_CMT": "t"})
    regions = [(f"R{i:02d}", name, rng.choice(["Direct Debit", "Prepay"])) for i, name in enumerate(
        ["Northern", "Yorkshire", "East Midlands", "West Midlands", "Eastern", "London", "South Eastern", "Southern",
         "South Western", "South Wales", "North Wales", "Merseyside", "North Scotland", "South Scotland"], 1)]
    town_region = {t: rng.choice(regions) for t in TOWNS}
    town_place = {t: (rng.uniform(50.2, 55.0), rng.uniform(-4.5, 1.2)) for t in TOWNS}
    tariffs = Skewed([("STD", "Standard Variable"), ("FIX12", "Fixed 12 Months"), ("FIX24", "Fixed 24 Months"),
                      ("ECO7", "Economy 7"), ("GRN", "Green Saver"), ("EVN", "EV Night Rate"),
                      ("BUS1", "Business Small"), ("BUS2", "Business Large"), ("SOL", "Solar Export")], 1.0)
    sites = []
    postcodes = distinct(rng, 2000, uk_postcode)
    for i in range(2000):
        town = rng.choice(TOWNS)
        lat, lon = town_place[town]
        sites.append((f"S{i + 1:05d}", town, postcodes[i], round(lat + rng.uniform(-.05, .05), 4),
                      round(lon + rng.uniform(-.05, .05), 4), f"E{digits(rng, 2)}K{digits(rng, 6)}",
                      digits(rng, 13, "12"), rng.random() < 0.05))
    pick_site = Skewed(sites, 0.55)
    readers = [11, 12, 15, 22, 27, 33, 104, 111, 118, 222, 305, 333]
    for i in range(n):
        site, town, postcode, lat, lon, meter, mpan, solar = pick_site.pick(rng)
        region, region_name, usual = town_region[town]
        tariff, tariff_name = tariffs.pick(rng)
        start = day(rng, date(2023, 1, 1), 640)
        end = plus(start, rng.choice([28, 30, 31, 90, 91]))
        before, usage = rng.randint(200, 97000), int(rng.lognormvariate(5.4, 0.8))
        s.rows.append({
            "RDG_ID": 700100 + i, "MTR_NO": meter, "MPAN": mpan, "SITE_CD": site, "SITE_TOWN": town,
            "POSTCD": postcode, "LAT": lat, "LON": lon, "REGION_CD": region, "REGION_NM": region_name,
            "TARIFF_CD": tariff, "TARIFF_DESC": tariff_name, "PREV_RDG_DT": start, "CURR_RDG_DT": end,
            "BILL_DT": plus(end, rng.randint(0, 12)), "CONTRACT_END_DT": plus(end, rng.randint(-40, 700)),
            "LAST_INSP_DT": plus(end, -rng.randint(1, 700) if rng.random() < 0.94 else rng.randint(1, 60)),
            "PREV_RDG": before, "CURR_RDG": rng.choice([11111, 22222, 99999]) if rng.random() < 0.0006 else before + usage,
            "USAGE_KWH": usage, "NET_EXPORT_KWH": rng.randint(20, 400) * (1 if solar else -1) if solar or i % 3 == 0 else 0,
            "VOLT_DEV_PCT": round(rng.gauss(1.1, 1.2), 2), "STAND_CHG": round(rng.uniform(8, 19), 2),
            "BAL_AMT": round(rng.gauss(85, 45), 2), "RDR_ID": rng.choice(readers),
            "FAULT_CD": "0000" if rng.random() < 0.95 else rng.choice(["0012", "0107", "2040", "0033"]),
            "PAY_METH": mostly(rng, usual, ["Direct Debit", "Prepay", "Card", "Cash"], 0.9),
            "RDR_CMT": note(rng, ["Dog on site", "METER BEHIND GATE", "Estimated, no access", "Glass cracked"], 0.08)})
    s.blank("LAST_INSP_DT", 0.35)
    s.blank("RDR_ID", 0.1)
    s.blank("PAY_METH", 0.05, ["N/A", "-"])
    s.blank("POSTCD", 0.01)
    s.spaced = ["SITE_TOWN", "TARIFF_DESC"]
    s.can("shape", "MTR_NO", breaks=["o", "extra", "lost"], old=lambda r, v: v[-6:] + "/" + v[1:3])
    s.can("dummy_number", "MPAN")
    s.can("shape", "MPAN", breaks=["lost", "sci", "o"])
    s.can("negative", "USAGE_KWH")
    s.can("negative", "STAND_CHG")
    s.can("date_order", "CURR_RDG_DT", "PREV_RDG_DT")
    s.can("date_order", "BILL_DT", "CURR_RDG_DT")
    s.can("code_name", "SITE_TOWN", "SITE_CD", ways=["typo", "other", "odd"], odd=["Westhaven", "Upper Marle"])
    s.can("code_name", "REGION_NM", "REGION_CD", ways=["typo", "other"])
    s.can("code_name", "TARIFF_DESC", "TARIFF_CD", ways=NAME_WAYS, odd=["Old Heating Rate", "Staff Tariff"])
    s.fine("negative", "NET_EXPORT_KWH", None, "exported minus imported energy")
    s.fine("negative", "VOLT_DEV_PCT", None, "deviation from the nominal voltage")
    s.fine("negative", "BAL_AMT", None, "a balance: a few accounts are in credit")
    s.fine("negative", "LON", None, "longitude, west is negative")
    s.fine("shape", "POSTCD", None, "UK postcodes have several valid shapes")
    s.fine("date_order", "CONTRACT_END_DT", "BILL_DT", "the last bill can follow the end of the contract")
    s.fine("date_order", "CURR_RDG_DT", "LAST_INSP_DT", "inspections have no fixed order with readings")
    s.fine("code_name", "PAY_METH", "REGION_CD", "a region has a usual way of paying")
    s.fine("dummy_number", "CURR_RDG", None, "a counter can really show 11111 or 99999")
    s.fine("dummy_number", "RDR_ID", None, "short staff numbers such as 111 and 222")
    s.fine("dummy_number", "FAULT_CD", None, "0000 is the code for no fault")
    return s


def hotel(rng, n):
    d = "%d-%b-%Y"
    s = Sheet(rng, {
        "folio_no": "t", "booking_ref": "t", "hotel_code": "t", "hotel_name": "t", "hotel_city": "t", "room_no": "i",
        "room_type_code": "t", "room_type": "t", "guest_name": "t", "guest_birth_date": d, "companion_birth_date": d,
        "guest_phone": "t", "passport_no": "t", "loyalty_no": "t", "booked_on": d, "free_cancel_until": d,
        "arrival": d, "departure": d, "invoice_date": d, "adults": "i", "children": "i", "room_rate": "2",
        "minibar": "2", "bill_adjustment": "2", "rate_vs_last_year_pct": "1", "total_bill": "t", "channel": "t",
        "special_requests": "t"})
    channels = ["Direct", "Agency", "Web portal", "Corporate"]
    hotels = Skewed([(c, f"{a} {b}", t, rng.choice(channels[:3])) for c, a, b, t in [
        ("HRB", "Harbour View", "Hotel", "Falmouth"), ("OAK", "The Oak", "Lodge", "Buxton"),
        ("STN", "Station", "Inn", "York"), ("GRD", "Garden Court", "Hotel", "Bath"),
        ("CLF", "Clifftop", "Resort", "Poole"), ("MKT", "Market Square", "Rooms", "Norwich"),
        ("LAK", "Lakeside", "Manor", "Keswick"), ("AIR", "Runway", "Express", "Reading")]], 0.7)
    types = Skewed([("SGL", "Single Room"), ("DBL", "Double Room"), ("TWN", "Twin Room"), ("FAM", "Family Suite"),
                    ("JSU", "Junior Suite"), ("ACC", "Accessible Double")], 0.7)
    for i in range(n):
        code, name, city, usual = hotels.pick(rng)
        type_code, type_name = types.pick(rng)
        booked = day(rng, date(2023, 1, 5), 660)
        arrival = plus(booked, int(rng.expovariate(1 / 35)))
        nights = rng.choices([1, 2, 3, 4, 7, 14], [35, 28, 15, 10, 9, 3])[0]
        rate = money(rng, 118, 0.3)
        minibar = money(rng, 14) if rng.random() < 0.3 else 0.0
        fix = rng.choice([-10.0, -25.0, -15.5, 12.0, 20.0]) if rng.random() < 0.06 else 0.0
        passport = rng.choices([digits(rng, 9, "123456789"), f"{letters(rng, 1)}{digits(rng, 8)}",
                                f"{letters(rng, 2)}{digits(rng, 7)}", f"C{digits(rng, 2)}{letters(rng, 2)}{digits(rng, 4)}"],
                               [55, 20, 15, 10])[0]
        s.rows.append({
            "folio_no": f"F-{2200 + i:06d}", "booking_ref": "".join(rng.choices(BLOCK_LETTERS + "23456789", k=7)),
            "hotel_code": code, "hotel_name": name, "hotel_city": city,
            "room_no": rng.choice([101, 102, 104, 107, 110, 111, 112, 203, 205, 208, 214, 222, 301, 306, 333, 402]),
            "room_type_code": type_code, "room_type": type_name, "guest_name": person(rng),
            "guest_birth_date": day(rng, date(1945, 1, 1), 21000),
            "companion_birth_date": day(rng, date(1945, 1, 1), 21000) if rng.random() < 0.4 else None,
            "guest_phone": world_phone(rng), "passport_no": passport, "loyalty_no": digits(rng, 9, "456"),
            "booked_on": booked, "free_cancel_until": plus(arrival, -rng.choice([1, 2, 3])), "arrival": arrival,
            "departure": plus(arrival, nights),
            "invoice_date": booked if rng.random() < 0.11 else plus(arrival, nights + rng.choice([0, 0, 0, 1, 5])),
            "adults": rng.choice([1, 2, 2, 2, 3]), "children": rng.randint(1, 3) if rng.random() < 0.12 else 0,
            "room_rate": rate, "minibar": minibar, "bill_adjustment": fix,
            "rate_vs_last_year_pct": round(rng.gauss(6, 5), 1),
            "total_bill": f"{max(1, rate * nights + minibar + fix):,.2f}", "channel": mostly(rng, usual, channels, 0.88),
            "special_requests": note(rng, ["Late arrival after 22:00", "extra pillows", "High floor please",
                                           "2 parking spaces", "Allergic to nuts"], 0.3)})
    s.blank("loyalty_no", 0.55)
    s.blank("passport_no", 0.2, ["N/A", "-"])
    s.blank("guest_phone", 0.08)
    s.blank("free_cancel_until", 0.3)
    s.spaced = ["guest_name", "special_requests", "hotel_name"]
    s.can("shape", "folio_no", breaks=["zero", "sep", "o", "extra", "othersep"], old=lambda r, v: "FOL" + v[-4:])
    s.can("dummy_number", "guest_phone")
    s.can("dummy_number", "loyalty_no")
    s.can("shape", "loyalty_no", breaks=["o", "extra", "lost"])
    s.can("negative", "room_rate")
    s.can("negative", "minibar")
    s.can("negative", "adults")
    s.can("date_order", "departure", "arrival")
    s.can("date_order", "arrival", "booked_on")
    s.can("code_name", "hotel_name", "hotel_code", ways=NAME_WAYS, odd=["Seaview Guest House"])
    s.can("code_name", "hotel_city", "hotel_code", ways=["typo", "other", "odd"], odd=["Whitby", "Leeds"])
    s.can("code_name", "room_type", "room_type_code", ways=["typo", "other", "odd"], odd=["Penthouse", "Dormitory"])
    s.fine("negative", "bill_adjustment", None, "corrections go both ways")
    s.fine("negative", "rate_vs_last_year_pct", None, "a percentage change")
    s.fine("shape", "booking_ref", None, "random letters and digits: no fixed positions")
    s.fine("shape", "passport_no", None, "passports of several countries")
    s.fine("shape", "guest_phone", None, "phones of several countries")
    s.fine("shape", "total_bill", None, "amounts with a thousands comma when needed")
    s.fine("date_order", "free_cancel_until", "booked_on", "last-minute bookings are past the free period")
    s.fine("date_order", "invoice_date", "departure", "prepaid stays are invoiced when booked")
    s.fine("date_order", "companion_birth_date", "guest_birth_date", "birth dates of two people")
    s.fine("code_name", "channel", "hotel_code", "a hotel has a usual channel")
    s.fine("dummy_number", "room_no", None, "rooms 111, 222 and 333 exist")
    s.fine("dummy_number", "children", None, "a quantity that is mostly zero")
    return s


def lab(rng, n):
    stamp = "%Y-%m-%d %H:%M"
    s = Sheet(rng, {
        "SampleId": "t", "ClientCode": "t", "ClientName": "t", "ClientPhone": "t", "BillingAccount": "t",
        "TestCode": "t", "TestName": "t", "Unit": "t", "Method": "t", "MethodVersion": "t", "InstrumentSerial": "t",
        "ReagentLot": "t", "CollectedAt": stamp, "ReceivedAt": stamp, "RegisteredOn": "%Y-%m-%d",
        "AnalysedAt": stamp, "ReportedAt": stamp, "ReagentOpenedAt": stamp, "InstrumentServicedOn": "%Y-%m-%d",
        "VolumeMl": "1", "StorageTempC": "1", "Result": "4", "BlankCorrected": "4", "ZScore": "2", "PriceEur": "2",
        "AnalystId": "i", "Comment": "t"})
    analytes = ("Lead Cadmium Nickel Zinc Copper Iron Arsenic Mercury Nitrate Nitrite Phosphate Sulphate Chloride "
                "Fluoride Ammonium Calcium Magnesium Sodium Potassium Boron Selenium Barium Chromium Cobalt").split()
    media = ["Water", "Soil", "Food", "Air Filter", "Sludge"]
    methods = ["ICP-MS", "Ion Chromatography", "Photometry", "Titration"]
    tests = [(f"T{i:03d}", f"{a} in {m}", {"Water": "mg/L", "Air Filter": "ug/m3"}.get(m, "mg/kg"), rng.choice(methods))
             for i, (a, m) in enumerate(((a, m) for a in analytes for m in media), 1)]
    rng.shuffle(tests)
    pick_test = Skewed(tests, 0.9)
    clients = Skewed([(f"CL-{i:04d}", name, us_phone(rng).replace("(", "").replace(") ", "-"), digits(rng, 8, "0123456"))
                      for i, name in enumerate(distinct(rng, 240, firm), 1)], 0.8)
    serials = [f"MX{digits(rng, 5)}" for _ in range(9)] + [f"{digits(rng, 4)}-{letters(rng, 2)}-{digits(rng, 2)}"
                                                         for _ in range(4)] + [f"SN {digits(rng, 9)}" for _ in range(2)]
    lots = [f"{digits(rng, 6)}" for _ in range(30)] + [f"LOT-{letters(rng, 1)}{digits(rng, 3)}" for _ in range(12)]
    pick_serial, pick_lot = Skewed(serials, 0.6), Skewed(lots, 0.3)
    for i in range(n):
        client, client_name, phone, account = clients.pick(rng)
        code, test, unit, method = pick_test.pick(rng)
        collected = at(rng, day(rng, date(2024, 1, 2), 330))
        received = later(rng, collected, 30, 4300)
        analysed = later(rng, received, 60, 9000)
        result = round(rng.lognormvariate(-1, 1.1), 4)
        s.rows.append({
            "SampleId": f"S24-{310 + i:05d}", "ClientCode": client, "ClientName": client_name, "ClientPhone": phone,
            "BillingAccount": account, "TestCode": code, "TestName": test, "Unit": unit,
            "Method": mostly(rng, method, methods, 0.95),
            "MethodVersion": rng.choice(["v1.9", "v1.9", "v1.10", "v1.10.2", "v2.0", "v2.0-rc1"]),
            "InstrumentSerial": pick_serial.pick(rng), "ReagentLot": pick_lot.pick(rng), "CollectedAt": collected,
            "ReceivedAt": received, "RegisteredOn": received.date(), "AnalysedAt": analysed,
            "ReportedAt": later(rng, analysed, 20, 6000),
            "ReagentOpenedAt": min(analysed, later(rng, collected, -30000, 3000)), "InstrumentServicedOn":
                plus(collected.date(), rng.randint(1, 20) if rng.random() < 0.05 else -rng.randint(1, 180)),
            "VolumeMl": round(rng.choice([10, 25, 50, 100, 250]) * rng.uniform(0.9, 1.0), 1),
            "StorageTempC": round(rng.choices([4, 20, -20, -80], [70, 18, 9, 3])[0] + rng.gauss(0, 0.6), 1),
            "Result": result, "BlankCorrected": round(result - abs(rng.gauss(0, 0.03)), 4),
            "ZScore": round(rng.gauss(0, 1), 2), "PriceEur": rng.choice([18.5, 24.0, 32.0, 45.0, 60.0]),
            "AnalystId": rng.choice([1042, 1077, 1111, 1203, 2222, 2310, 3006]),
            "Comment": note(rng, ["Slightly cloudy", "Repeat x2", "Bottle not full", "dilution 1:10"], 0.12)})
    s.blank("ReagentOpenedAt", 0.1)
    s.blank("ReagentLot", 0.05, ["N/A", "-"])
    s.blank("VolumeMl", 0.04)
    s.blank("ClientPhone", 0.03)
    s.spaced = ["ClientName", "Comment", "Method"]
    s.can("shape", "SampleId", breaks=["zero", "sep", "o", "extra", "othersep"], old=lambda r, v: v[4:] + "/24")
    s.can("shape", "ClientCode", breaks=["zero", "sep", "prefix", "o"])
    s.can("shape", "BillingAccount", breaks=["zero", "extra", "o"])
    s.can("dummy_number", "BillingAccount")
    s.can("dummy_number", "ClientPhone", plain=True)
    s.can("negative", "VolumeMl")
    s.can("negative", "PriceEur")
    s.can("date_order", "ReceivedAt", "CollectedAt")
    s.can("date_order", "AnalysedAt", "ReceivedAt")
    s.can("date_order", "ReportedAt", "AnalysedAt")
    s.can("code_name", "ClientName", "ClientCode", ways=NAME_WAYS, odd=["Walk-in client", "Internal QC"])
    s.can("code_name", "TestName", "TestCode", ways=["typo", "other"])
    s.can("code_name", "Unit", "TestCode", ways=["other"])
    s.fine("negative", "StorageTempC", None, "freezers at -20 and -80")
    s.fine("negative", "BlankCorrected", None, "tiny results fall below zero after the blank is subtracted")
    s.fine("negative", "ZScore", None, "a z-score is centred on zero")
    s.fine("shape", "InstrumentSerial", None, "each maker has its own serial format")
    s.fine("shape", "ReagentLot", None, "two suppliers, two lot formats")
    s.fine("shape", "MethodVersion", None, "version numbers")
    s.fine("date_order", "RegisteredOn", "ReceivedAt", "same day; one has a time and the other has not")
    s.fine("date_order", "CollectedAt", "ReagentOpenedAt", "a bottle is opened when needed")
    s.fine("date_order", "CollectedAt", "InstrumentServicedOn", "service dates are not tied to samples")
    s.fine("code_name", "Method", "TestCode", "a test has a usual method, and an accepted second one")
    s.fine("dummy_number", "AnalystId", None, "staff numbers 1111 and 2222 are real")
    return s


def enrolments(rng, n):
    d = "%m/%d/%Y"
    s = Sheet(rng, {
        "Student ID": "t", "Student Name": "t", "Birth Date": d, "Sibling Birth Date": d, "Home ZIP": "t",
        "Home State": "t", "Emergency Phone": "t", "National ID": "t", "Programme Code": "t", "Programme": "t",
        "Faculty": "t", "Course Code": "t", "Course Title": "t", "Room": "t", "Term": "t", "Applied On": d,
        "Admitted On": d, "Enrolled On": d, "Withdrawn On": d, "Fee Due On": d, "Fee Paid On": d, "Tuition Fee": "2",
        "Scholarship": "2", "Fee Balance": "2", "Credits": "i", "Mark Change": "i", "Locker No": "i",
        "Transcript Ref": "t"})
    faculties = {"Science": ["Physics", "Chemistry", "Biology", "Mathematics", "Geology"],
                 "Humanities": ["History", "Philosophy", "Linguistics", "Archaeology"],
                 "Engineering": ["Civil Engineering", "Electrical Engineering", "Robotics", "Shipbuilding"],
                 "Business": ["Accounting", "Marketing", "Finance", "Tourism Management"]}
    states = ["Ohio", "Texas", "Maine", "Oregon", "Vermont"]
    programmes = [(f"{level}-{subject[:3].upper()}", f"{'BSc' if level == 'B' else 'MSc'} {subject}", faculty,
                   rng.choice(states[:2]))
                  for faculty, subjects in faculties.items() for subject in subjects for level in "BM"]
    rng.shuffle(programmes)
    pick_programme = Skewed(programmes, 0.8)
    topics = "Statics Optics Ethics Genetics Algebra Logic Markets Minerals Syntax Control Tax Design".split()
    stems = ["Introduction to {}", "Advanced {}", "{} Workshop", "Topics in {}", "Applied {}", "{} and Society"]
    titles = distinct(rng, 60, lambda r: r.choice(stems).format(r.choice(topics)))
    rooms = [f"{b}{r}" for b in "ABC" for r in (101, 102, 204, 310)]
    courses = Skewed([(f"{rng.choice(['PHY', 'CHM', 'HIS', 'ENG', 'BUS'])}{110 + 7 * i}" + ("L" if i % 8 == 3 else ""),
                       t, rng.choice(rooms)) for i, t in enumerate(titles)], 0.6)
    for i in range(n):
        code, programme, faculty, usual = pick_programme.pick(rng)
        course, title, room = courses.pick(rng)
        applied = day(rng, date(2021, 9, 1), 1000)
        admitted = plus(applied, rng.randint(10, 120))
        enrolled = plus(admitted, rng.randint(5, 90))
        due = plus(enrolled, 30)
        fee = rng.choice([3200.0, 4100.0, 5600.0, 7250.0])
        s.rows.append({
            "Student ID": f"U{rng.randint(20000, 999999):07d}", "Student Name": person(rng),
            "Birth Date": day(rng, date(1988, 1, 1), 5800),
            "Sibling Birth Date": day(rng, date(1988, 1, 1), 5800) if rng.random() < 0.2 else None,
            "Home ZIP": f"{rng.choice([rng.randint(1001, 9899), rng.randint(10001, 99499), rng.randint(10001, 99499)]):05d}",
            "Home State": mostly(rng, usual, states, 0.85), "Emergency Phone": us_phone(rng),
            "National ID": digits(rng, 9, "123456789"), "Programme Code": code, "Programme": programme,
            "Faculty": faculty, "Course Code": course, "Course Title": title, "Room": mostly(rng, room, rooms, 0.93),
            "Term": f"{enrolled.year} {'Spring' if enrolled.month < 7 else 'Autumn'}", "Applied On": applied,
            "Admitted On": admitted, "Enrolled On": enrolled,
            "Withdrawn On": plus(enrolled, rng.randint(6, 200)) if rng.random() < 0.15 else None, "Fee Due On": due,
            "Fee Paid On": plus(due, rng.randint(1, 45) if rng.random() < 0.1 else -rng.randint(0, 28)),
            "Tuition Fee": fee, "Scholarship": rng.choice([500.0, 1000.0, 1500.0]) if rng.random() < 0.25 else 0.0,
            "Fee Balance": round(rng.choice([0, 0, 0, 200, 450.5, 800]) - (90 if rng.random() < 0.04 else 0), 2),
            "Credits": rng.choice([5, 10, 15, 20]), "Mark Change": rng.choice([0] * 14 + [1, 2, 3, 5, -1, -2]),
            "Locker No": rng.randint(1, 480), "Transcript Ref": f"TR{9870 + i}"})
    s.blank("Fee Paid On", 0.07)
    s.blank("National ID", 0.12, ["N/A", "-"])
    s.blank("Locker No", 0.4)
    s.blank("Emergency Phone", 0.02)
    s.spaced = ["Student Name", "Course Title", "Programme"]
    s.can("shape", "Student ID", breaks=["zero", "o", "extra", "lost"], old=lambda r, v: v[-5:] + "-U")
    s.can("shape", "Home ZIP", breaks=["zero"])
    s.can("dummy_number", "Emergency Phone", plain=True)
    s.can("dummy_number", "National ID")
    s.can("negative", "Tuition Fee")
    s.can("negative", "Scholarship")
    s.can("negative", "Credits")
    s.can("date_order", "Admitted On", "Applied On")
    s.can("date_order", "Enrolled On", "Admitted On")
    s.can("date_order", "Withdrawn On", "Enrolled On")
    s.can("code_name", "Programme", "Programme Code", ways=["typo", "other", "odd"], odd=["Foundation Year"])
    s.can("code_name", "Faculty", "Programme Code", ways=["typo", "other", "odd"], odd=["Medicine", "Law"])
    s.can("code_name", "Course Title", "Course Code", ways=["typo", "other"])
    s.fine("negative", "Fee Balance", None, "a balance: a few students overpaid")
    s.fine("negative", "Mark Change", None, "marks go up or down after review")
    s.fine("shape", "Course Code", None, "lab courses end in L")
    s.fine("shape", "Transcript Ref", None, "a running number that grew from 4 to 5 digits")
    s.fine("date_order", "Fee Due On", "Fee Paid On", "most pay in time, some late")
    s.fine("date_order", "Sibling Birth Date", "Birth Date", "birth dates of two people")
    s.fine("code_name", "Home State", "Programme Code", "a programme draws mostly from one state")
    s.fine("code_name", "Room", "Course Code", "courses have a usual room and sometimes move")
    s.fine("dummy_number", "Locker No", None, "lockers 11, 111, 222 exist")
    return s


def garage(rng, n):
    d = "%d/%m/%Y"
    s = Sheet(rng, {
        "job_no": "t", "registration": "t", "vin": "t", "model_code": "t", "model_name": "t", "make": "t",
        "workshop_code": "t", "workshop_town": "t", "customer_no": "t", "customer_name": "t", "customer_mobile": "t",
        "trade_account_no": "t", "first_registered": d, "booked_in": d, "work_started": d, "work_finished": d,
        "collected_on": d, "inspection_expiry": d, "warranty_end": d, "odometer_km": "i", "labour_hours": "1",
        "parts_cost": "2", "goodwill_adjustment": "2", "wheel_camber_deg": "2", "coolant_freeze_point_c": "i",
        "main_part_no": "t", "tyre_brand": "t", "technician_no": "i", "job_notes": "t"})
    brands = ["Gripton", "Roadhold", "Trackline", "Veloce"]
    makes = {"Aurelia": ["Swift", "Comet", "Estate", "Metro"], "Brandt": ["C1", "C3", "Cargo", "Tourer"],
             "Kinoko": ["Mini", "Hopper", "Trail"], "Norvik": ["Fjord", "Tundra", "City"]}
    models = [(f"{m[:2].upper()}{100 + 10 * i}", f"{m} {name}", m, rng.choice(brands))
              for m, names in makes.items() for i, name in enumerate(names)]
    rng.shuffle(models)
    pick_model = Skewed(models, 0.7)
    shops = Skewed([(f"WS{i}", t) for i, t in enumerate(rng.sample(TOWNS, 7), 1)], 0.6)
    customers = Skewed([(f"0{digits(rng, 5)}", name, f"07{digits(rng, 3)} {digits(rng, 3)} {digits(rng, 3)}")
                        for name in distinct(rng, max(20, n // 4), person)], 0.6)
    customers.items = list({c[0]: c for c in customers.items}.values())
    customers = Skewed(customers.items, 0.6)
    for i in range(n):
        model, model_name, make, brand = pick_model.pick(rng)
        shop, town = shops.pick(rng)
        customer, name, mobile = customers.pick(rng)
        first = day(rng, date(2008, 1, 1), 5200)
        booked = day(rng, date(2023, 1, 3), 650)
        started = plus(booked, rng.choice([0, 0, 0, 1, 2]))
        finished = plus(started, rng.choice([0, 0, 1, 1, 2, 5]))
        plate = rng.choices([f"{letters(rng, 2)}{digits(rng, 2)} {letters(rng, 3)}",
                             f"{letters(rng, 1)}{rng.randint(1, 999)} {letters(rng, 3)}",
                             f"{rng.randint(1, 99)} {letters(rng, 3)}"], [84, 11, 5])[0]
        part = rng.choice([f"{digits(rng, 3)}-{digits(rng, 5)}", f"{digits(rng, 3)}-{digits(rng, 5)}",
                           f"GR{digits(rng, 6)}", f"{letters(rng, 2)}.{digits(rng, 3)}.{digits(rng, 2)}"])
        s.rows.append({
            "job_no": f"J/{booked.year}/{140 + i:05d}", "registration": plate,
            "vin": "".join(rng.choices("ABCDEFGHJKLMNPRSTUVWXYZ0123456789", k=11)) + digits(rng, 6),
            "model_code": model, "model_name": model_name, "make": make, "workshop_code": shop, "workshop_town": town,
            "customer_no": customer, "customer_name": name, "customer_mobile": mobile,
            "trade_account_no": digits(rng, 8, "123456789") if rng.random() < 0.35 else None, "first_registered": first,
            "booked_in": booked, "work_started": started, "work_finished": finished,
            "collected_on": plus(finished, rng.choice([0, 0, 1, 1, 3, 6])),
            "inspection_expiry": plus(booked, rng.randint(-25, 330)), "warranty_end": plus(first, 1095),
            "odometer_km": rng.randint(900, 240000), "labour_hours": round(rng.uniform(0.5, 9), 1),
            "parts_cost": money(rng, 140, 0.9),
            "goodwill_adjustment": -money(rng, 30) if rng.random() < 0.04 else 0.0,
            "wheel_camber_deg": round(rng.gauss(-0.4, 0.5), 2), "coolant_freeze_point_c": -rng.randint(18, 42),
            "main_part_no": part, "tyre_brand": mostly(rng, brand, brands, 0.92),
            "technician_no": rng.choice([7, 11, 14, 22, 33, 41, 222]),
            "job_notes": note(rng, ["Knocking from front left", "customer waiting", "Replace pads in 5000 km",
                                    "Courtesy car no. 3", "Oil leak, monitor"], 0.5)})
    s.blank("inspection_expiry", 0.06)
    s.blank("main_part_no", 0.15, ["N/A", "-"])
    s.blank("wheel_camber_deg", 0.6)
    s.blank("customer_mobile", 0.07, ["-"])
    s.spaced = ["customer_name", "job_notes", "model_name"]
    s.can("shape", "job_no", breaks=["sep", "o", "extra", "othersep", "lost"], old=lambda r, v: "JOB" + v[-4:])
    s.can("shape", "customer_no", breaks=["zero"])
    s.can("dummy_number", "customer_mobile", plain=True)
    s.can("dummy_number", "trade_account_no")
    s.can("negative", "odometer_km")
    s.can("negative", "labour_hours")
    s.can("negative", "parts_cost")
    s.can("date_order", "work_finished", "work_started")
    s.can("date_order", "collected_on", "work_finished")
    s.can("date_order", "booked_in", "first_registered")
    s.can("code_name", "model_name", "model_code", ways=NAME_WAYS, odd=["Unknown import", "Kit car"])
    s.can("code_name", "make", "model_code", ways=["typo", "other", "odd"], odd=["Halden"])
    s.can("code_name", "workshop_town", "workshop_code", ways=["typo", "other", "odd"], odd=["Mobile van"])
    s.can("code_name", "customer_name", "customer_no", ways=["typo", "other"])
    s.fine("negative", "goodwill_adjustment", None, "a discount written as a negative adjustment")
    s.fine("negative", "wheel_camber_deg", None, "camber angles are negative or positive")
    s.fine("negative", "coolant_freeze_point_c", None, "freezing points of coolant")
    s.fine("shape", "registration", None, "new, old and personal number plates")
    s.fine("shape", "vin", None, "17 mixed letters and digits")
    s.fine("shape", "main_part_no", None, "part numbers of several makers")
    s.fine("date_order", "inspection_expiry", "booked_in", "some cars come in after their inspection ran out")
    s.fine("date_order", "warranty_end", "booked_in", "old cars are out of warranty")
    s.fine("code_name", "tyre_brand", "model_code", "a model has a usual tyre, owners choose")
    s.fine("dummy_number", "technician_no", None, "short staff numbers such as 22 and 222")
    return s


def rentals(rng, n):
    d = "%Y-%m-%d"
    s = Sheet(rng, {
        "leaseNo": "t", "propertyRef": "t", "flatNo": "i", "floorLevel": "i", "postcode": "t", "areaCode": "t",
        "areaName": "t", "agentCode": "t", "agentName": "t", "landlordRef": "t", "landlordName": "t", "tenantName": "t",
        "tenantPhone": "t", "depositSchemeNo": "t", "firstTenantBirth": d, "secondTenantBirth": d, "listedOn": d,
        "signedOn": d, "leaseStart": d, "leaseEnd": d, "gasCheckOn": d, "noticeGivenOn": d, "movedOutOn": d,
        "bedrooms": "i", "monthlyRent": "2", "deposit": "2", "arrearsBalance": "2", "rentChangePct": "1",
        "heatingType": "t"})
    heating = ["Gas boiler", "Electric", "Heat pump", "District"]
    areas = Skewed([(f"A{i:02d}", name, rng.choice(heating[:3])) for i, name in enumerate(
        ["Old Town", "Riverside", "Station Quarter", "North Docks", "Castle Hill", "Market Ward", "Mill Lane",
         "University", "South Park", "West End", "Garden Suburb", "Canal Side"], 1)], 0.6)
    agents = Skewed([(f"AG{i:02d}", name) for i, name in enumerate(distinct(
        rng, 9, lambda r: f"{r.choice(LAST)} & {r.choice(LAST)} Lettings"), 1)], 0.7)
    landlords = Skewed([(f"L{i:03d}", name) for i, name in enumerate(distinct(rng, 60, person), 1)], 0.9)
    for i in range(n):
        area, area_name, usual = areas.pick(rng)
        agent, agent_name = agents.pick(rng)
        landlord, landlord_name = landlords.pick(rng)
        start = day(rng, date(2021, 1, 1), 1000)
        signed = plus(start, rng.randint(1, 6) if rng.random() < 0.07 else -rng.randint(1, 40))
        end = plus(start, rng.choice([182, 364, 364, 364, 729]))
        rent = round(money(rng, 950, 0.3) / 5) * 5.0
        left = rng.random() < 0.45
        notice = plus(start, rng.randint(60, 170))
        s.rows.append({
            "leaseNo": f"LSE/{start.year}/{30 + i:04d}", "propertyRef": f"{rng.choice(['HSE', 'FLT', 'STU'])}-{digits(rng, 4)}",
            "flatNo": rng.choice([1, 2, 3, 4, 5, 6, 8, 11, 12, 14, 22, 111]) if rng.random() < 0.7 else None,
            "floorLevel": rng.choices([-1, 0, 1, 2, 3, 4], [4, 30, 30, 20, 10, 6])[0],
            "postcode": uk_postcode(rng) if rng.random() < 0.88
            else f"{rng.choice(['D', 'T', 'H'])}{digits(rng, 2)} {letters(rng, 1)}{digits(rng, 1)}{letters(rng, 2)}",
            "areaCode": area, "areaName": area_name, "agentCode": agent, "agentName": agent_name,
            "landlordRef": landlord, "landlordName": landlord_name, "tenantName": person(rng),
            "tenantPhone": f"07{digits(rng, 9)}", "depositSchemeNo": digits(rng, 10, "123456789"),
            "firstTenantBirth": day(rng, date(1960, 1, 1), 15500),
            "secondTenantBirth": day(rng, date(1960, 1, 1), 15500) if rng.random() < 0.45 else None,
            "listedOn": plus(min(signed, start), -rng.randint(3, 60)), "signedOn": signed, "leaseStart": start,
            "leaseEnd": end, "gasCheckOn": plus(start, rng.randint(2, 25) if rng.random() < 0.1 else -rng.randint(1, 300)),
            "noticeGivenOn": notice if left else None, "movedOutOn": plus(notice, rng.randint(20, 62)) if left else None,
            "bedrooms": rng.choices([0, 1, 2, 3, 4], [8, 30, 35, 20, 7])[0], "monthlyRent": rent,
            "deposit": round(rent * 1.15, 2),
            "arrearsBalance": round(rng.choice([0, 0, 0, 0, rent, rent / 2]) - (rng.uniform(5, 80) if rng.random() < 0.08 else 0), 2),
            "rentChangePct": round(rng.choice([0, 0, 2, 3, 4.5, 5, 6.2]) if rng.random() < 0.96 else -rng.uniform(1, 5), 1),
            "heatingType": mostly(rng, usual, heating, 0.9)})
    s.blank("tenantPhone", 0.04, ["N/A"])
    s.blank("depositSchemeNo", 0.09, ["-"])
    s.blank("gasCheckOn", 0.12)
    s.spaced = ["tenantName", "agentName"]
    s.can("shape", "leaseNo", breaks=["sep", "o", "extra", "lost", "othersep"], old=lambda r, v: "L" + v[6:8] + "-" + v[-3:])
    s.can("shape", "propertyRef", breaks=["sep", "prefix", "extra", "othersep"])
    s.can("shape", "tenantPhone", breaks=["zero"])
    s.can("dummy_number", "tenantPhone")
    s.can("dummy_number", "depositSchemeNo")
    s.can("negative", "monthlyRent")
    s.can("negative", "deposit")
    s.can("date_order", "leaseEnd", "leaseStart")
    s.can("date_order", "movedOutOn", "noticeGivenOn")
    s.can("date_order", "signedOn", "listedOn")
    s.can("code_name", "agentName", "agentCode", ways=["typo", "other", "short", "odd"], odd=["Private landlord"])
    s.can("code_name", "areaName", "areaCode", ways=["typo", "other", "odd"], odd=["Harbour Heights"])
    s.can("code_name", "landlordName", "landlordRef", ways=["typo", "other"])
    s.fine("negative", "floorLevel", None, "-1 is the basement")
    s.fine("negative", "arrearsBalance", None, "a balance: some tenants paid ahead")
    s.fine("negative", "rentChangePct", None, "a percentage change")
    s.fine("shape", "postcode", None, "postcodes of two countries, several valid shapes")
    s.fine("date_order", "leaseStart", "signedOn", "some leases are signed after moving in")
    s.fine("date_order", "leaseStart", "gasCheckOn", "some checks are done after the start")
    s.fine("date_order", "secondTenantBirth", "firstTenantBirth", "birth dates of two people")
    s.fine("date_order", "leaseEnd", "movedOutOn", "tenants may leave before or after the lease ends")
    s.fine("code_name", "heatingType", "areaCode", "an area has a usual heating type")
    s.fine("dummy_number", "flatNo", None, "flats 11, 22 and 111 exist")
    s.fine("dummy_number", "bedrooms", None, "0 bedrooms is a studio")
    return s


def bank(rng, n):
    d, stamp = "%d/%m/%Y", "%d/%m/%Y %H:%M"
    s = Sheet(rng, {
        "TXN_ID": "i", "ACCT_NO": "t", "CUST_NM": "t", "TAX_REF": "t", "SORT_CD": "t", "BR_CD": "t", "BR_NM": "t",
        "BR_CITY": "t", "TXN_TYP_CD": "t", "TXN_TYP_DESC": "t", "CHNL": "t", "CCY": "t", "ACCT_OPEN_DT": d,
        "TXN_TS": stamp, "POST_TS": stamp, "VALUE_DT": d, "LAST_LOGIN_DT": d, "ID_ISSUE_DT": d, "ID_EXPIRY_DT": d,
        "AMT": "2", "FEE_AMT": "2", "BAL_AFTER": "2", "FX_RATE": "4", "FX_MARGIN_PCT": "2", "CHQ_NO": "t",
        "PAYEE_IBAN": "t", "MERCH_CAT": "i", "WARN_FLAGS": "t", "NARRATIVE": "t"})
    channels = ["Counter", "ATM", "Mobile", "Web"]
    towns = rng.sample(TOWNS, 24)
    kinds = ["High Street", "Market Place", "Station Road", "Business Centre"]
    sorts = distinct(rng, 45, lambda r: f"{digits(r, 2, '1234')}-{digits(r, 2)}-{digits(r, 2)}")
    branches = Skewed([(f"{1000 + 13 * i}", f"{t} {k}", t, rng.choice(channels), sorts[i]) for i, (t, k) in enumerate(
        distinct(rng, 45, lambda r: (r.choice(towns), r.choice(kinds))))], 0.7)
    types = Skewed([("DEP", "Cash Deposit", 1), ("WDL", "Cash Withdrawal", -1), ("TRI", "Transfer In", 1),
                    ("TRO", "Transfer Out", -1), ("CRD", "Card Payment", -1), ("CHQ", "Cheque Paid", -1),
                    ("INT", "Interest Credit", 1), ("SAL", "Salary Credit", 1), ("REV", "Reversal", 1)], 0.5)
    accounts = []
    for number in distinct(rng, max(40, n // 6), lambda r: digits(r, 8)):
        issued = day(rng, date(2014, 1, 1), 2800)
        accounts.append((number, person(rng), f"{digits(rng, 3, '123456789')}{digits(rng, 7)}",
                         day(rng, date(2005, 1, 1), 6300), issued, plus(issued, 3652),
                         branches.pick(rng)))
    pick_account = Skewed(accounts, 0.6)
    for i in range(n):
        account, name, tax, opened, issued, expiry, home = pick_account.pick(rng)
        branch, branch_name, city, usual, _ = home if rng.random() < 0.9 else branches.pick(rng)
        code, text, sign = types.pick(rng)
        when = at(rng, day(rng, date(2023, 1, 2), 620), 6, 22)
        posted = later(rng, when, 1, 2600)
        foreign = rng.random() < 0.08
        iban = rng.choices([f"GB{digits(rng, 2)}{letters(rng, 4)}{digits(rng, 14)}", f"DE{digits(rng, 20)}",
                            f"NL{digits(rng, 2)}{letters(rng, 4)}{digits(rng, 10)}", f"FR{digits(rng, 25)}"],
                           [70, 14, 10, 6])[0]
        s.rows.append({
            "TXN_ID": 220300 + i, "ACCT_NO": account, "CUST_NM": name, "TAX_REF": tax, "SORT_CD": home[4],
            "BR_CD": branch, "BR_NM": branch_name, "BR_CITY": city, "TXN_TYP_CD": code, "TXN_TYP_DESC": text,
            "CHNL": mostly(rng, usual, channels, 0.86), "CCY": rng.choice(["EUR", "USD", "CHF"]) if foreign else "GBP",
            "ACCT_OPEN_DT": opened, "TXN_TS": when, "POST_TS": posted,
            "VALUE_DT": plus(posted.date(), rng.choices([-3, -1, 0, 1, 2], [2, 4, 70, 18, 6])[0]),
            "LAST_LOGIN_DT": plus(when.date(), rng.randint(-60, 25)), "ID_ISSUE_DT": issued, "ID_EXPIRY_DT": expiry,
            "AMT": round(sign * money(rng, 90, 1.1), 2), "FEE_AMT": rng.choice([0.0, 0.0, 0.0, 0.5, 1.25, 3.0]),
            "BAL_AFTER": money(rng, 1500, 0.9) if rng.random() < 0.97 else -money(rng, 120),
            "FX_RATE": round(rng.uniform(0.75, 1.3), 4) if foreign else None,
            "FX_MARGIN_PCT": round(rng.gauss(1.5, 0.9), 2) if foreign else None,
            "CHQ_NO": f"{rng.randint(100, 98999):06d}" if code == "CHQ" else None,
            "PAYEE_IBAN": iban if code == "TRO" else None,
            "MERCH_CAT": rng.choice([5411, 5541, 5555, 5812, 4111, 5999]) if code == "CRD" else None,
            "WARN_FLAGS": "00000000" if rng.random() < 0.96 else rng.choice(["00000100", "00100000", "01000001"]),
            "NARRATIVE": note(rng, ["Rent flat 4", "GROCERIES", "Invoice 2023-114", "birthday gift", "Gym 12 months"], 0.4)})
    s.blank("LAST_LOGIN_DT", 0.25)
    s.blank("TAX_REF", 0.1, ["N/A"])
    s.blank("SORT_CD", 0.01)
    s.spaced = ["CUST_NM", "BR_NM", "NARRATIVE"]
    s.can("shape", "SORT_CD", breaks=["sep", "o", "extra", "othersep"], old=lambda r, v: v.replace("-", ""))
    s.can("shape", "CHQ_NO", breaks=["zero"])
    s.can("shape", "ACCT_NO", breaks=["zero", "extra", "o"])
    s.can("dummy_number", "ACCT_NO")
    s.can("dummy_number", "TAX_REF")
    s.can("negative", "FEE_AMT")
    s.can("negative", "FX_RATE")
    s.can("date_order", "POST_TS", "TXN_TS")
    s.can("date_order", "ID_EXPIRY_DT", "ID_ISSUE_DT")
    s.can("date_order", "TXN_TS", "ACCT_OPEN_DT")
    s.can("code_name", "BR_NM", "BR_CD", ways=NAME_WAYS, odd=["Closed branch", "Head Office"])
    s.can("code_name", "BR_CITY", "BR_CD", ways=["typo", "other"])
    s.can("code_name", "TXN_TYP_DESC", "TXN_TYP_CD", ways=NAME_WAYS, odd=["Misc", "Standing Order"])
    s.can("code_name", "CUST_NM", "ACCT_NO", ways=["typo", "other"])
    s.fine("negative", "AMT", None, "money out is negative")
    s.fine("negative", "BAL_AFTER", None, "a few accounts are overdrawn")
    s.fine("negative", "FX_MARGIN_PCT", None, "a margin that is sometimes a loss")
    s.fine("shape", "PAYEE_IBAN", None, "IBAN length depends on the country")
    s.fine("date_order", "VALUE_DT", "POST_TS", "some entries are back-valued")
    s.fine("date_order", "TXN_TS", "LAST_LOGIN_DT", "logging in is not tied to a transaction")
    s.fine("code_name", "BR_CD", "ACCT_NO", "customers mostly, not always, use their home branch")
    s.fine("code_name", "BR_NM", "SORT_CD", "the sort code belongs to the account, not to the branch used")
    s.fine("code_name", "CHNL", "BR_CD", "a branch has a usual channel")
    s.fine("dummy_number", "TXN_ID", None, "a running number that passes 222222")
    s.fine("dummy_number", "WARN_FLAGS", None, "eight switches, usually all off")
    s.fine("dummy_number", "MERCH_CAT", None, "5555 is one of the merchant categories")
    return s


def stock(rng, n):
    d = "%m/%d/%Y"
    s = Sheet(rng, {
        "Count_Id": "t", "Item_Code": "t", "Item_Desc": "t", "Category": "t", "GTIN": "t", "Supplier_Code": "t",
        "Supplier_Name": "t", "Supplier_Part": "t", "Warehouse_Code": "t", "Warehouse_Name": "t", "Bin": "t",
        "Pallet_No": "t", "Lot_No": "t", "Manufactured_On": d, "Received_On": d, "Previous_Count_On": d,
        "Counted_On": d, "Expires_On": d, "Last_Sold_On": d, "System_Qty": "i", "Counted_Qty": "i",
        "Variance_Qty": "i", "Damaged_Qty": "i", "Unit_Cost": "2", "Variance_Value": "2", "Reorder_Level": "i",
        "Storage_Temp_C": "1", "Counter_Badge": "i", "Scanner_Version": "t", "Remarks": "t"})
    ranges = {"Dairy": ["Butter", "Yoghurt", "Cheddar"], "Frozen": ["Peas", "Pizza", "Prawns"],
              "Dry Goods": ["Rice", "Pasta", "Flour", "Lentils"], "Drinks": ["Cola", "Apple Juice", "Tonic"],
              "Household": ["Bleach", "Sponges", "Foil"]}
    looks = "Organic Classic Family Value Premium Catering Light Smoked Rustic Baby".split()
    sizes = ["250g", "500g", "1kg", "5kg", "6 pack", "12 pack", "24 pack"]
    houses = [("W01", "Northern Hub"), ("W02", "Dockside Cold Store"), ("W03", "Ring Road Depot"),
              ("W04", "City Fulfilment"), ("W05", "Overflow Barn")]
    suppliers = [(f"{4000 + 7 * i}", name, rng.randrange(4)) for i, name in enumerate(distinct(rng, 70, firm))]
    items, parts = [], set()
    for text in distinct(rng, 850, lambda r: (lambda c: (c, f"{r.choice(looks)} {r.choice(ranges[c])} {r.choice(sizes)}"))
                         (r.choice(list(ranges)))):
        supplier, part = rng.choice(suppliers), None
        while part is None or part in parts:
            part = [digits(rng, 5), f"{letters(rng, 2)}-{digits(rng, 4)}",
                    f"{digits(rng, 3)}.{digits(rng, 3)}.{digits(rng, 1)}",
                    f"{letters(rng, 3)}{digits(rng, 2)}/{letters(rng, 1)}"][supplier[2]]
        parts.add(part)
        gtin = digits(rng, rng.choices([13, 8, 14], [80, 12, 8])[0], "123456789")
        items.append((text, supplier, part, gtin, rng.choice(houses), money(rng, 6), rng.randint(5, 80)))
    codes = distinct(rng, len(items), lambda r: f"{r.randint(1, 60):02d}-{digits(r, 4)}-{digits(r, 2)}")
    pick_item = Skewed(list(zip(codes, items)), 0.7)
    for i in range(n):
        code, ((category, desc), supplier, part, gtin, home, cost, level) = pick_item.pick(rng)
        house = home if rng.random() < 0.93 else rng.choice(houses)
        counted_on = day(rng, date(2024, 1, 8), 320)
        received = plus(counted_on, -rng.randint(0, 120))
        made = plus(received, -rng.randint(1, 60))
        system = int(rng.lognormvariate(3.6, 0.9))
        expires = plus(made, rng.choice([120, 240, 365, 730]))
        sold = plus(received, rng.randint(1, 90) if rng.random() < 0.9 else -rng.randint(1, 30))
        gap = rng.choice([-1, -1, -2, -3, -6, 1, 2]) if rng.random() < 0.13 else 0
        counted = max(0, system + gap)
        s.rows.append({
            "Count_Id": f"CNT-{9120 + i}", "Item_Code": code, "Item_Desc": desc, "Category": category, "GTIN": gtin,
            "Supplier_Code": supplier[0], "Supplier_Name": supplier[1], "Supplier_Part": part,
            "Warehouse_Code": house[0], "Warehouse_Name": house[1],
            "Bin": f"{rng.choice('ABCDEF')}-{rng.randint(1, 24):02d}-{rng.randint(1, 5)}" if rng.random() < 0.88
            else rng.choice(["FLOOR 1", "FLOOR 2", "BULK-12", "COLD ROOM"]),
            "Pallet_No": f"00{digits(rng, 16, '123456789')}", "Lot_No": f"L{rng.randint(850, 1900)}",
            "Manufactured_On": made, "Received_On": received, "Previous_Count_On": plus(counted_on, -rng.randint(28, 95)),
            "Counted_On": counted_on, "Expires_On": expires,
            "Last_Sold_On": min(sold, expires, counted_on),
            "System_Qty": system, "Counted_Qty": counted, "Variance_Qty": counted - system,
            "Damaged_Qty": rng.randint(1, 5) if rng.random() < 0.03 else 0, "Unit_Cost": cost,
            "Variance_Value": round((counted - system) * cost, 2), "Reorder_Level": level,
            "Storage_Temp_C": round({"Frozen": -19, "Dairy": 3.5}.get(category, 15) + rng.gauss(0, 1), 1),
            "Counter_Badge": rng.choice([19, 44, 58, 77, 111, 160, 444]),
            "Scanner_Version": rng.choice(["5.9", "5.10", "5.10.1", "6.0b"]),
            "Remarks": note(rng, ["Label unreadable", "found 2 behind rack", "RECOUNT", "box open"], 0.1)})
    s.blank("Last_Sold_On", 0.15)
    s.blank("Pallet_No", 0.1, ["N/A", "-"])
    s.blank("GTIN", 0.02)
    s.blank("Expires_On", 0.2)
    s.spaced = ["Item_Desc", "Supplier_Name", "Remarks"]
    s.can("shape", "Item_Code", breaks=["zero", "sep", "o", "extra", "lost"], old=lambda r, v: "IT" + v[3:7])
    s.can("shape", "Pallet_No", breaks=["zero", "sci", "lost"])
    s.can("dummy_number", "Pallet_No")
    s.can("dummy_number", "GTIN")
    s.can("negative", "Counted_Qty")
    s.can("negative", "Unit_Cost")
    s.can("negative", "Reorder_Level")
    s.can("date_order", "Expires_On", "Manufactured_On")
    s.can("date_order", "Counted_On", "Received_On")
    s.can("date_order", "Counted_On", "Previous_Count_On")
    s.can("code_name", "Item_Desc", "Item_Code", ways=["typo", "other", "short"])
    s.can("code_name", "Category", "Item_Code", ways=["other", "typo", "odd"], odd=["Seasonal", "Bakery"])
    s.can("code_name", "Supplier_Name", "Supplier_Code", ways=NAME_WAYS, odd=["Cash purchase"])
    s.can("code_name", "Warehouse_Name", "Warehouse_Code", ways=["typo", "other", "odd"], odd=["Returns Shed"])
    s.fine("negative", "Variance_Qty", None, "counted minus expected stock")
    s.fine("negative", "Variance_Value", None, "value of the stock difference")
    s.fine("negative", "Storage_Temp_C", None, "frozen goods are kept below zero")
    s.fine("shape", "Count_Id", None, "a running number that grew from 4 to 5 digits")
    s.fine("shape", "Supplier_Part", None, "each supplier has its own part format")
    s.fine("shape", "GTIN", None, "8, 13 and 14 digit barcodes are all valid")
    s.fine("shape", "Bin", None, "rack positions, plus floor and bulk areas")
    s.fine("shape", "Lot_No", None, "lot numbers grew from 3 to 4 digits")
    s.fine("date_order", "Last_Sold_On", "Received_On", "the last sale can be from the delivery before")
    s.fine("date_order", "Expires_On", "Counted_On", "a count can find expired stock")
    s.fine("code_name", "Warehouse_Code", "Item_Code", "items have a home warehouse and overflow elsewhere")
    s.fine("dummy_number", "Damaged_Qty", None, "a quantity that is nearly always zero")
    s.fine("dummy_number", "Counter_Badge", None, "badges 111 and 444 are real")
    return s


def telecom(rng, n):
    stamp = "%Y-%m-%dT%H:%M:%S"
    s = Sheet(rng, {
        "ticket.number": "t", "ticket.opened_at": stamp, "ticket.acknowledged_at": stamp, "ticket.target_at": stamp,
        "ticket.resolved_at": stamp, "ticket.closed_at": stamp, "ticket.times_reopened": "i", "customer.id": "t",
        "customer.name": "t", "customer.phone": "t", "customer.contact_line": "t", "customer.contract_end": "%Y-%m-%d",
        "device.imei": "t", "device.mac": "t", "device.firmware": "t", "plan.code": "t", "plan.name": "t",
        "site.code": "t", "site.town": "t", "fault.code": "t", "fault.category": "t", "team.name": "t",
        "agent.last_login": stamp, "metrics.signal_dbm": "i", "metrics.snr_db": "1", "metrics.latency_ms": "i",
        "work.minutes": "i", "bill.credit_given": "2", "bill.balance": "2", "note": "t"})
    teams = ["Field North", "Field South", "Core Network", "Billing Desk", "Device Support"]
    plans = Skewed([(f"P{i:02d}{k}", f"{a} {b}") for i, (a, b, k) in enumerate(
        ((a, b, k) for a in ["Fibre", "Mobile", "Business"] for b, k in
         [("Basic", "B"), ("Plus", "P"), ("Max", "M"), ("Family", "F"), ("Unlimited", "U")]), 1)], 0.8)
    categories = {"Connection": 9, "Billing": 6, "Hardware": 8, "Speed": 5, "Roaming": 4}
    faults = [(f"{c[0]}{i:03d}", c, rng.choice(teams)) for c, count in categories.items() for i in range(1, count + 1)]
    rng.shuffle(faults)
    pick_fault = Skewed(faults, 0.8)
    sites = Skewed([(f"{t[:3].upper()}-{i:03d}", t) for i, t in enumerate(rng.choices(TOWNS, k=380), 1)], 0.7)
    numbers = distinct(rng, max(40, n // 2), lambda r: f"C{r.randint(1500, 980000):08d}")
    customers = Skewed([(c, person(rng), f"44{digits(rng, 10, '7')}") for c in numbers], 0.4)
    office = "448005550100"                     # the shared switchboard of a big client
    for i in range(n):
        customer, name, phone = customers.pick(rng)
        plan, plan_name = plans.pick(rng)
        site, town = sites.pick(rng)
        fault, category, team = pick_fault.pick(rng)
        opened = at(rng, day(rng, date(2024, 2, 1), 300), 0, 23) + timedelta(seconds=rng.randrange(60))
        acknowledged = opened + timedelta(seconds=rng.randint(20, 14000))
        resolved = acknowledged + timedelta(seconds=int(rng.lognormvariate(10.3, 1)) + 60)
        s.rows.append({
            "ticket.number": f"TT-{9940 + i}", "ticket.opened_at": opened, "ticket.acknowledged_at": acknowledged,
            "ticket.target_at": opened + timedelta(hours=rng.choice([24, 48, 72])), "ticket.resolved_at": resolved,
            "ticket.closed_at": resolved + timedelta(seconds=rng.randint(60, 260000)),
            "ticket.times_reopened": rng.randint(1, 3) if rng.random() < 0.05 else 0, "customer.id": customer,
            "customer.name": name, "customer.phone": phone,
            "customer.contact_line": office if rng.random() < 0.18 else f"44{digits(rng, 10, '12')}",
            "customer.contract_end": plus(opened.date(), rng.randint(-30, 720)),
            "device.imei": digits(rng, 15, "3568"), "device.mac": ":".join(f"{rng.randrange(256):02X}" for _ in range(6)),
            "device.firmware": rng.choice(["2.9.1", "2.10.0", "2.10.14", "3.0.0-beta", "R7"]), "plan.code": plan,
            "plan.name": plan_name, "site.code": site, "site.town": town, "fault.code": fault,
            "fault.category": category, "team.name": mostly(rng, team, teams, 0.94),
            "agent.last_login": opened + timedelta(minutes=rng.randint(-3000, 900)),
            "metrics.signal_dbm": -rng.randint(48, 118), "metrics.snr_db": round(rng.gauss(14, 7), 1),
            "metrics.latency_ms": int(rng.lognormvariate(3.6, 0.6)) + 1, "work.minutes": int(rng.lognormvariate(3.2, 0.8)) + 1,
            "bill.credit_given": rng.choice([5.0, 10.0, 25.0]) if rng.random() < 0.3 else 0.0,
            "bill.balance": round(rng.gauss(38, 19), 2),
            "note": note(rng, ["Router rebooted 3 times", "customer will call back", "NO ACCESS", "SIM swapped",
                               "Line test ok 12:40"], 0.45)})
        if rng.random() < 0.05:                     # not solved yet
            s.rows[-1].update({"ticket.resolved_at": None, "ticket.closed_at": None})
    s.blank("device.imei", 0.18, ["N/A"])
    s.blank("customer.phone", 0.03)
    s.blank("metrics.snr_db", 0.3)
    s.blank("customer.contract_end", 0.2)
    s.blank("device.mac", 0.1, ["-"])
    s.spaced = ["customer.name", "note", "plan.name"]
    s.can("shape", "customer.id", breaks=["zero", "o", "extra", "lost"], old=lambda r, v: "CUS" + v[-5:])
    s.can("shape", "site.code", breaks=["sep", "prefix", "o", "othersep"])
    s.can("shape", "device.imei", breaks=["lost", "sci", "extra"])
    s.can("dummy_number", "customer.phone")
    s.can("dummy_number", "device.imei")
    s.can("negative", "metrics.latency_ms")
    s.can("negative", "work.minutes")
    s.can("negative", "bill.credit_given")
    s.can("date_order", "ticket.acknowledged_at", "ticket.opened_at")
    s.can("date_order", "ticket.resolved_at", "ticket.opened_at")
    s.can("date_order", "ticket.closed_at", "ticket.resolved_at")
    s.can("code_name", "plan.name", "plan.code", ways=NAME_WAYS, odd=["Staff SIM", "Legacy ADSL"])
    s.can("code_name", "site.town", "site.code", ways=["typo", "other", "odd"], odd=["Eastmoor"])
    s.can("code_name", "fault.category", "fault.code", ways=["other", "typo", "odd"], odd=["General"])
    s.fine("negative", "metrics.signal_dbm", None, "signal strength is always negative")
    s.fine("negative", "metrics.snr_db", None, "very poor lines go below zero")
    s.fine("negative", "bill.balance", None, "a balance: a few customers are in credit")
    s.fine("shape", "ticket.number", None, "a running number that grew from 4 to 5 digits")
    s.fine("shape", "device.mac", None, "hexadecimal: letters and digits anywhere")
    s.fine("shape", "device.firmware", None, "version numbers of several makers")
    s.fine("date_order", "ticket.target_at", "ticket.resolved_at", "a target: most tickets make it, some do not")
    s.fine("date_order", "customer.contract_end", "ticket.opened_at", "customers still call after the contract ends")
    s.fine("date_order", "ticket.opened_at", "agent.last_login", "logins are not tied to tickets")
    s.fine("code_name", "team.name", "fault.code", "a fault has a usual team, others help out")
    s.fine("dummy_number", "customer.contact_line", None, "one real switchboard number shared by many rows")
    s.fine("dummy_number", "ticket.times_reopened", None, "a count that is nearly always zero")
    return s


# name -> (maker, rows at scale 1)
DOMAINS = {
    "claims": (claims, 3000), "freight": (freight, 4200), "library": (library, 1500), "meters": (meters, 6000),
    "hotel": (hotel, 1200), "lab": (lab, 2500), "enrolments": (enrolments, 1800), "garage": (garage, 900),
    "rentals": (rentals, 450), "bank": (bank, 5000), "stock": (stock, 3500), "telecom": (telecom, 2600),
}


def make(out_dir, seed=1, files=None, scale=1.0):
    """Write the CSV files and truth.json into out_dir; return the truth."""
    names = list(files or DOMAINS)
    unknown = [name for name in names if name not in DOMAINS]
    if unknown:
        raise ValueError(f"Unknown file(s): {', '.join(unknown)}. Choose from: {', '.join(DOMAINS)}")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    truth = {"seed": seed, "files": {}}
    for name in names:
        maker, rows = DOMAINS[name]
        # Each file has its own random stream, so --files does not change a file's content.
        rng = random.Random(f"{seed}:{name}")
        sheet = maker(rng, max(40, round(rows * scale)))
        truth["files"][f"{name}.csv"] = finish(sheet, out / f"{name}.csv")
    with open(out / "truth.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(truth, f, indent=1)
    return truth


def main():
    parser = argparse.ArgumentParser(description="Make synthetic CSV files with planted mistakes and their truth.")
    parser.add_argument("--out", required=True, help="folder for the CSV files and truth.json")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--files", help="comma-separated names, for example claims,freight (default: all)")
    parser.add_argument("--scale", type=float, default=1.0, help="multiplies the number of rows")
    args = parser.parse_args()
    files = [f.strip() for f in args.files.split(",") if f.strip()] if args.files else None
    truth = make(args.out, args.seed, files, args.scale)
    for name, info in truth["files"].items():
        print(f"{name:16} {info['rows']:6} rows  {len(info['planted']):2} planted  "
              f"{len(info['also_fair']):2} also fair  {len(info['clean']):2} clean look-alikes")


if __name__ == "__main__":
    main()
