"""src/database.py -- PHASE 1: build the database. A DEDICATED FILE: one
function, one responsibility -- the matrix schema and the database build.

Why it stands alone: the DATABASE is where the combinatorial matrix stuff
lives -- the corpus tables are its present slice, and the matrix's own
tables (the permutation-definitions structures) land HERE as their phase
is designed. Blurring the schema with the phases that consume it would
make both less auditable.

The database is matrix.db at the repo root -- script-built, NEVER
committed (constraint 1). Re-runs are idempotent (CREATE IF NOT EXISTS);
existing data (the used flags) survives untouched.
"""
import os
import sqlite3

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(REPO, "matrix.db")

# The matrix schema -- the corpus tables (the SETTLED importer spec,
# branch note 01a2b808) are the present slice:
#   titles: index (rowid PK; 'index' is a SQLite keyword: quoted) /
#           strata / content (NOCASE) / used, UNIQUE (strata, content)
#   bodies: index (rowid PK) / content (NOCASE) / used, UNIQUE (content)
# The combinatorial matrix tables join this DDL when their phase lands.
DDL = """
CREATE TABLE IF NOT EXISTS titles (
    "index" INTEGER PRIMARY KEY,
    strata TEXT NOT NULL,
    content TEXT NOT NULL COLLATE NOCASE,
    used INTEGER NOT NULL DEFAULT 0,
    UNIQUE (strata, content)
);
CREATE TABLE IF NOT EXISTS bodies (
    "index" INTEGER PRIMARY KEY,
    content TEXT NOT NULL COLLATE NOCASE,
    used INTEGER NOT NULL DEFAULT 0,
    UNIQUE (content)
);
"""


def build_database():
    """Create/ensure matrix.db from the DDL; return the connection."""
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(DDL)
    conn.commit()
    return conn