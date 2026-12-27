"""src/corpus_import.py -- PHASE 2: import the corpus. A DEDICATED FILE:
the walk + designation + dedupe logic, one responsibility.

The settled spec (branch note 01a2b808), verbatim in behavior:
  - walk corpus/ ALPHABETICALLY, opening each json in turn;
  - per-entry designation roll: <=40 chars -> title 90% of the time;
    41+ -> body 90%; the other 10% FLIPS, seed-dependent (FIXED CONSTANT
    seed, reset at run start -- a full re-walk reproduces the
    designations; re-imports are idempotent and never touch used flags);
  - title designations take strata ROUND-ROBIN C/I/O/R
    (chain/intention/open_item/ruling), starting at C, NAIVE ADVANCE --
    the counter advances per title designation PROCESSED, including
    dedupe-ignored ones (the importer never branches on insert outcome);
  - INSERT OR IGNORE: SQLite's UNIQUE constraints handle the dedupe
    (zero importer dedupe logic) -- per-(strata,content) duplicates
    within titles dedupe; the same text coexists across strata; bodies
    dedupe on content alone; NOCASE: case-only differences collide,
    first wins;
  - rows carry nothing from the source book beyond the text.

The schema it writes lives in src/database.py (phase 1's dedicated file).
"""
import io
import json
import os
import random

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS_DIR = os.path.join(REPO, "corpus")

# the strata round-robin cycle (naive advance, starting at C)
STRATA_CYCLE = "CIOR"


def import_corpus(conn, seed):
    """The import walk; returns the stats dict. The seed arrives FROM
    THE LAUNCHER (Generate.py holds it -- the single source of truth;
    this module carries no seed of its own)."""
    files = sorted(name for name in os.listdir(CORPUS_DIR)
                   if name.lower().endswith(".json"))
    rng = random.Random(seed)   # reset at run start -- reproducibility
    strata_rr = 0               # naive advance, starting at C
    stats = {"files": 0, "entries": 0, "titles": 0, "bodies": 0,
             "flips": 0, "title_ignored": 0, "body_ignored": 0,
             "strata": {s: 0 for s in STRATA_CYCLE}}
    for name in files:
        path = os.path.join(CORPUS_DIR, name)
        with io.open(path, encoding="utf-8") as f:
            entries = json.load(f)
        if not isinstance(entries, list) or not all(
                isinstance(e, str) for e in entries):
            raise ValueError(f"{name}: not a JSON array of strings")
        stats["files"] += 1
        stats["entries"] += len(entries)
        for entry in entries:
            # the designation roll: <=40 -> title, 41+ -> body; the
            # other 10% flips (seed-dependent)
            base_is_title = len(entry) <= 40
            if rng.random() < 0.10:
                is_title = not base_is_title
                stats["flips"] += 1
            else:
                is_title = base_is_title
            if is_title:
                stratum = STRATA_CYCLE[strata_rr % 4]
                strata_rr += 1          # naive advance: processed, not
                stats["titles"] += 1    # inserted -- ignored ones too
                cur = conn.execute(
                    "INSERT OR IGNORE INTO titles (strata, content) "
                    "VALUES (?, ?)", (stratum, entry))
                if cur.rowcount == 0:
                    stats["title_ignored"] += 1
                else:
                    stats["strata"][stratum] += 1
            else:
                stats["bodies"] += 1
                cur = conn.execute(
                    "INSERT OR IGNORE INTO bodies (content) VALUES (?)",
                    (entry,))
                if cur.rowcount == 0:
                    stats["body_ignored"] += 1
        conn.commit()
    return stats


def run(conn, seed):
    """Phase entry: run the import, print the stats, return them."""
    print(f"[corpus] phase 2: import (seed {seed})")
    stats = import_corpus(conn, seed)
    print(f"[corpus]   files: {stats['files']}, "
          f"entries: {stats['entries']}")
    print(f"[corpus]   titles designated: {stats['titles']} "
          f"(dedupe-ignored: {stats['title_ignored']})")
    print(f"[corpus]   bodies designated: {stats['bodies']} "
          f"(dedupe-ignored: {stats['body_ignored']})")
    print(f"[corpus]   flips taken: {stats['flips']}")
    print("[corpus]   strata (inserted):", stats["strata"])
    t, b = conn.execute(
        "SELECT COUNT(*), (SELECT COUNT(*) FROM bodies) FROM titles"
    ).fetchone()
    print(f"[corpus]   table totals: titles={t}, bodies={b}")
    used = conn.execute(
        "SELECT (SELECT COUNT(*) FROM titles WHERE used = 1), "
        "(SELECT COUNT(*) FROM bodies WHERE used = 1)").fetchone()
    print(f"[corpus]   used flags: titles={used[0]}, bodies={used[1]}")
    return stats