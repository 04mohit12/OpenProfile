"""Writes the synthetic Sample Pair Manager workbooks (.xls, BIFF8). No real data.

Every person, phone, PAN and address below is made up by this script. The
layout is the one MDM exports for pair review:

  Sheet "Sample Pairs": Same? | Pair number | Score | Original score |
      memrecno | Source | Has more data? | then SEGMENT|field columns,
      two rows per pair.
  Sheet "Score Counts": "Do NOT modify", total members, Score | Frequency.

It needs xlwt, which the app does not use, so it is not in requirements.txt:

  python -m pip install --target %TEMP%\\xlwt xlwt==1.3.0
  $env:PYTHONPATH = "$env:TEMP\\xlwt"
  python tools\\make_pair_file.py --out tests\\fixtures

Files written (always the same bytes for the same seed):
  pair_review_batch_a.xls           16 columns, nothing decided
  pair_review_batch_a_reviewed.xls  the same pairs, every one decided
  pair_review_batch_b.xls           other attribute columns and order (PAN,
                                    passport), some pairs decided
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

FIXED = ["Same?", "Pair number", "Score", "Original score", "memrecno", "Source", "Has more data?"]
BATCH_A = ["DOB|dateVal", "GENDER|attrVal", "PERADDRESS|address1", "PERADDRESS|city",
           "PERADDRESS|district", "PERADDRESS|postalcode", "PERADDRESS|subdistrict",
           "PERNAME|onmFirst", "PERPHONE|phNumber"]
BATCH_B = ["PERNAME|onmFirst", "PAN|idNumber", "PASSPORT|idNumber", "DOB|dateVal",
           "GENDER|attrVal", "PERPHONE|phNumber", "PEREMAIL|emailAddr",
           "PERADDRESS|address1", "PERADDRESS|city", "PERADDRESS|postalcode"]

FIRST_M = ["RAJESH", "ANIL", "SURESH", "VIKRAM", "MOHAN", "DEEPAK", "KIRAN", "ARUN", "NAVEEN", "GANESH"]
FIRST_F = ["PRIYA", "SUNITA", "KAVITA", "MEENA", "ANITA", "DIVYA", "LATHA", "REKHA", "POOJA", "SHALINI"]
MIDDLE = ["KUMAR", "PRASAD", "CHANDRA", "NATH", "MOHAN", "LAL"]
LAST = ["SHARMA", "VERMA", "IYER", "GUPTA", "NAIR", "REDDY", "PATEL", "JOSHI", "MENON", "DAS"]
PLACES = [("PUNE", "PUNE", "411001", "HAVELI"), ("NAGPUR", "NAGPUR", "440010", "NAGPUR URBAN"),
          ("KOCHI", "ERNAKULAM", "682016", "KANAYANNUR"), ("MYSURU", "MYSURU", "570001", "MYSURU"),
          ("JAIPUR", "JAIPUR", "302001", "SANGANER"), ("SALEM", "SALEM", "636001", "SALEM")]
STREETS = ["MG ROAD", "STATION ROAD", "TEMPLE STREET", "LAKE VIEW ROAD", "GANDHI NAGAR", "MARKET LANE"]
SOURCES = ["CRM", "LOANS", "CARDS", "DEPOSITS"]

# kind: (pairs, lowest score, highest score, what a reviewer would decide)
KINDS = {
    "exact": (16, 15.0, 21.5, "Yes"),
    "phone_format": (10, 13.5, 19.0, "Yes"),
    "initials": (12, 11.5, 17.5, "Yes"),
    "suffix": (8, 12.0, 17.0, "Yes"),
    "moved": (8, 9.5, 14.0, "Yes"),
    "placeholders": (12, 7.5, 12.0, "Maybe"),
    "partial": (12, 7.0, 11.5, "Maybe"),
    "huf": (6, 10.5, 14.5, "No"),
    "family": (12, 6.5, 12.5, "No"),
    "dob_conflict": (12, 4.0, 9.5, "No"),
    "chance": (12, 3.0, 7.0, "No"),
}


class People:
    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.number = 0

    def person(self) -> dict:
        r = self.rng
        self.number += 1
        n = self.number
        female = r.random() < 0.5
        first = r.choice(FIRST_F if female else FIRST_M)
        middle = r.choice([m for m in MIDDLE if m != first])
        last = r.choice(LAST)
        city, district, pin, sub = r.choice(PLACES)
        return {
            "first": first, "middle": middle, "last": last,
            "name": f"{first} {middle} {last}",
            "gender": "F" if female else "M",
            "dob": f"{r.randint(1955, 2001)}-{r.randint(1, 12):02d}-{r.randint(2, 28):02d}",
            "phone": f"90000{n:05d}",
            "pan": f"ZZZP{last[0]}{n:04d}Z",
            "passport": f"Z{n:07d}",
            "email": f"{first}.{last}{n}@example.com".lower(),
            "address": f"{r.randint(1, 240)} {r.choice(STREETS)}",
            "city": city, "district": district, "pin": pin, "sub": sub,
        }

    def pair(self, kind: str) -> tuple[dict, dict]:
        r = self.rng
        a = self.person()
        b = dict(a)
        other = self.person()
        if kind == "phone_format":
            b["phone"] = r.choice(["+91 ", "0", "91-"]) + a["phone"]
            b["address"] = a["address"].replace("ROAD", "RD")
        elif kind == "initials":
            b["name"] = f"{a['first'][0]} {a['middle'][0]} {a['last']}"
            b["pin"] = r.choice([a["pin"], "000000"])
            b["pan"] = r.choice([a["pan"], ""])
        elif kind == "suffix":
            b["name"] = f"{a['first']} {a['last']} {r.choice(['STAFF', 'STF', 'CODE 1182'])}"
            b["address"] = other["address"]
        elif kind == "moved":
            for key in ("address", "city", "district", "pin", "sub"):
                b[key] = other[key]
            b["dob"] = r.choice([a["dob"], "1900-01-01"])
        elif kind == "placeholders":
            for x in (a, b):
                x.update(dob="1900-01-01", pin="000000", gender="0", pan="", passport="")
            b["phone"] = ""
            b["address"] = other["address"]
        elif kind == "partial":
            b["name"] = f"{a['first']} {a['last']}"
            a["phone"], b["phone"] = "", other["phone"]
            b["dob"] = ""
            b["address"] = other["address"]
            a["pan"] = b["passport"] = ""
        elif kind == "huf":
            b["name"] = f"{a['first']} {a['last']} HUF"
            b["dob"] = ""
            b["gender"] = "0"
            b["pan"] = f"ZZZH{a['last'][0]}{self.number:04d}Z"
            b["passport"] = ""
        elif kind == "family":
            pool = [n for n in FIRST_F + FIRST_M if n != a["first"]]
            first = r.choice(pool)
            b["name"] = f"{first} {a['last']}"
            b["gender"] = "F" if first in FIRST_F else "M"
            b["dob"] = r.choice([other["dob"], "1900-01-01"])
            b["pan"], b["passport"] = other["pan"], ""
            b["email"] = other["email"]
        elif kind == "dob_conflict":
            b["dob"] = other["dob"]
            b["phone"] = r.choice([other["phone"], ""])
            b["address"] = other["address"]
            b["pan"] = r.choice([other["pan"], ""])
            b["passport"] = ""
            b["email"] = other["email"]
        elif kind == "chance":
            b = dict(other)
            b["last"] = a["last"]
            b["name"] = f"{other['first']} {a['last']}"
        return a, b


def cell(person: dict, column: str) -> str:
    key = {
        "DOB|dateVal": "dob", "GENDER|attrVal": "gender", "PERADDRESS|address1": "address",
        "PERADDRESS|city": "city", "PERADDRESS|district": "district", "PERADDRESS|postalcode": "pin",
        "PERADDRESS|subdistrict": "sub", "PERNAME|onmFirst": "name", "PERPHONE|phNumber": "phone",
        "PAN|idNumber": "pan", "PASSPORT|idNumber": "passport", "PEREMAIL|emailAddr": "email",
    }[column]
    return person[key]


def build(seed: int) -> tuple[list[dict], list[tuple[float, int]], int]:
    people = People(seed)
    pairs = []
    for kind, (count, low, high, decision) in KINDS.items():
        for _ in range(count):
            a, b = people.pair(kind)
            score = round(people.rng.uniform(low, high), 1)
            pairs.append({"kind": kind, "decision": decision, "score": score, "members": (a, b)})
    people.rng.shuffle(pairs)
    for number, pair in enumerate(pairs, start=1):
        pair["number"] = number
        pair["memrecno"] = (100000 + number * 2, 100001 + number * 2)
        pair["source"] = (people.rng.choice(SOURCES), people.rng.choice(SOURCES))
        pair["more"] = (people.rng.choice("YNN"), people.rng.choice("YNN"))
    # Pairs in the whole population, per score: far more of the low ones.
    counts = []
    for tenth in range(30, 216, 5):
        score = tenth / 10
        counts.append((score, int(9000 * 0.72 ** (score - 3)) + people.rng.randint(1, 9)))
    return pairs, counts, 482_310


def write(path: Path, columns: list[str], pairs, counts, total, decided) -> None:
    import xlwt

    book = xlwt.Workbook(encoding="utf-8")
    sheet = book.add_sheet("Sample Pairs")
    head = xlwt.easyxf("font: bold on; pattern: pattern solid, fore_colour gray25")
    same = xlwt.easyxf("pattern: pattern solid, fore_colour light_yellow; align: horiz center")
    plain = xlwt.easyxf("")
    for c, name in enumerate(FIXED + columns):
        sheet.write(0, c, name, head)
        sheet.col(c).width = 256 * (len(name) + 4)
    sheet.set_panes_frozen(True)
    sheet.set_horz_split_pos(1)
    row = 1
    for pair in pairs:
        for m in (0, 1):
            value = pair["decision"] if decided(pair) else None
            sheet.write(row, 0, value, same)            # None -> a styled blank cell
            sheet.write(row, 1, pair["number"], plain)
            sheet.write(row, 2, pair["score"], plain)
            sheet.write(row, 3, pair["score"], plain)
            sheet.write(row, 4, pair["memrecno"][m], plain)
            sheet.write(row, 5, pair["source"][m], plain)
            sheet.write(row, 6, pair["more"][m], plain)
            for c, column in enumerate(columns, start=len(FIXED)):
                text = cell(pair["members"][m], column)
                if text != "":                          # empty attributes have no cell at all
                    sheet.write(row, c, text, plain)
            row += 1
    sheet = book.add_sheet("Score Counts")
    sheet.write(0, 0, "Do NOT modify", head)
    sheet.write(1, 0, "Total members", plain)
    sheet.write(1, 1, total, plain)
    sheet.write(2, 0, "Score", head)
    sheet.write(2, 1, "Frequency", head)
    for i, (score, frequency) in enumerate(counts, start=3):
        sheet.write(i, 0, score, plain)
        sheet.write(i, 1, frequency, plain)
    book.save(str(path))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--json", type=Path, help="also write batch B as JSON (for the mock-up)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    pairs, counts, total = build(args.seed)
    write(args.out / "pair_review_batch_a.xls", BATCH_A, pairs, counts, total, lambda p: False)
    write(args.out / "pair_review_batch_a_reviewed.xls", BATCH_A, pairs, counts, total, lambda p: True)
    pairs_b, counts_b, total_b = build(args.seed + 1)
    write(args.out / "pair_review_batch_b.xls", BATCH_B, pairs_b, counts_b, total_b,
          lambda p: p["number"] <= 40)
    if args.json:
        args.json.write_text(json.dumps({
            "columns": BATCH_B, "total_members": total_b, "score_counts": counts_b,
            "pairs": [{
                "n": p["number"], "score": p["score"], "original": p["score"], "truth": p["decision"],
                "members": [{"memrecno": p["memrecno"][m], "source": p["source"][m], "more": p["more"][m],
                             "values": [cell(p["members"][m], c) for c in BATCH_B]} for m in (0, 1)],
            } for p in pairs_b],
        }, separators=(",", ":")), encoding="utf-8")
    print(f"{len(pairs)} pairs per file, {len(counts)} scores, written to {args.out}")


if __name__ == "__main__":
    main()
