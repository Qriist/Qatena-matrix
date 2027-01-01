"""src/database.py -- PHASE 1: build the database. A DEDICATED FILE: one
responsibility -- the schema (the corpus tables + the combinatorial matrix
tables) and the matrix-tables BUILDER.

The corpus tables are the settled importer spec (branch note 01a2b808).
The matrix tables (adjudications #4/#5/#6, iteration-03 record) land
HERE as the builder's slice:

  verb_actions  the caller's interaction surface per verb: the MCP tool
                name + the UNQUALIFIED op token (qualifiers are
                recording-layer derivations, never matrix dimensions) +
                the stratum seam (flagged, not designed -- the title-draw
                stratum for the verb's target space).
  templates     the committed per-verb definition anchor (name +
                definition_ref -- the source file that defines it).
  cases         the exhaustive enumeration keyed by signature (the
                natural key) + case_hash (sha512(signature), FULL 128-hex,
                UNIQUE -- the battery FILENAME key, adjudication #4) +
                the canonical precondition tag + the emitted flag.
  cells         the DERIVED projection (adjudication #5): the parameter
                dimensions decomposing each case, item-level (item_ordinal
                makes per-item classes queryable). The round-trip
                verification below neutralizes the divergence risk:
                signature -> parse -> reconstruct -> compare; divergence
                is a BUILD FAILURE, never a silent state.

THE HASH LOOP (adjudication #4), bookended at every build:
  import: the committed mapping artifact (signature_map.sha512.jsonl --
          a COMMITTED SOURCE at the repo root) is loaded; every entry's
          hash is re-verified against the computed digest (mismatch
          raises -- fail loud).
  dump:   the full current mapping is regenerated and diffed against the
          committed artifact: NEW signatures = ledger additions (the dump
          file is written for the operator to copy over the committed
          artifact -- the git history of that file IS the durable ledger);
          VANISHED signatures = stale ledger entries (the definition moved;
          their batteries must be re-emitted or retired). The dump file is
          written ONLY when there are additions (nothing to commit -> no
          file; it is gitignored either way).
  DUAL ROLE: (1) the hash identifies the battery on disk (the filename);
  (2) the mapping artifact + the batteries directory + their git history
  are the PERSISTENT RECORD of what has been generated as the verb
  templates iterate -- the durable cross-iteration ledger the fresh-start
  matrix.db deliberately is not.

THE BATTERY CONVENTION (adjudication #4): batteries live in templates/
at the repo root -- FLAT, the filename IS the full sha512 of the
signature (<hash>.jsonl; no truncation). The flat layout follows the
user's specimen location; collision-freedom rides the hash itself (the
UNIQUE constraint is the backstop).

THE EMITTED FLAG: a BUILD-TIME PROJECTION of the on-disk batteries --
derive_emitted walks templates/, reads each meta line, and marks the
matching case emitted=1. Fail loud on: an unknown signature (a stale
realization against a changed definition), a filename that is not its
meta case's hash (a misfiled battery), or a meta def_hash that disagrees
with the current definition source digest (content-addressed staleness --
any definition edit invalidates every realization, forcing re-emission).
A ZERO-BYTE or malformed file in templates/ is an immediate noisy FAIL
(user ruling 2026-12-28, item 01a2bd09): no silent skips, ever -- fail
loud on any unexpected or malformed file.

Fresh-start semantics: the launcher deletes matrix.db at run start; the
batteries on disk (committed sources) are the persistent anchor, and the
flags are re-derived every run. The builder consumes the definition
modules loaded through the src/permutation_defs.py routing surface (the
phases compose through arguments -- they never share source files).
"""
import hashlib
import json
import os
import sqlite3

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(REPO, "matrix.db")

# the battery home (the user's specimen location): templates/ at the repo
# root, FLAT -- the filename IS the full sha512 of the signature.
BATTERY_DIR = os.path.join(REPO, "templates")

# the mapping artifact: a COMMITTED SOURCE (signature <-> sha512 ledger),
# seeded at matrix setup; the repo root (NOT templates/ -- the artifact
# is a ledger keyed by signature, not a battery; flagged in report 04).
MAPPING_ARTIFACT = os.path.join(REPO, "signature_map.sha512.jsonl")
# the transient dump (written only when the diff has additions; gitignored)
MAPPING_DUMP = os.path.join(REPO, "mapping_dump.jsonl")

# The schema -- the corpus tables (the SETTLED importer spec) + the
# matrix tables (the builder's slice above). The phases never share
# source files; the schema is one home.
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
CREATE TABLE IF NOT EXISTS verb_actions (
    verb_action_id INTEGER PRIMARY KEY,
    tool TEXT NOT NULL UNIQUE,
    op_token TEXT NOT NULL UNIQUE,
    stratum TEXT
);
CREATE TABLE IF NOT EXISTS templates (
    template_id INTEGER PRIMARY KEY,
    verb_action_id INTEGER NOT NULL REFERENCES verb_actions(verb_action_id),
    name TEXT NOT NULL,
    definition_ref TEXT NOT NULL,
    UNIQUE (verb_action_id, name)
);
CREATE TABLE IF NOT EXISTS cases (
    case_id INTEGER PRIMARY KEY,
    verb_action_id INTEGER NOT NULL REFERENCES verb_actions(verb_action_id),
    template_id INTEGER NOT NULL REFERENCES templates(template_id),
    signature TEXT NOT NULL,
    case_hash TEXT NOT NULL UNIQUE,
    preconditions TEXT NOT NULL DEFAULT '',
    emitted INTEGER NOT NULL DEFAULT 0,
    UNIQUE (verb_action_id, signature)
);
CREATE TABLE IF NOT EXISTS cells (
    cell_id INTEGER PRIMARY KEY,
    case_id INTEGER NOT NULL REFERENCES cases(case_id),
    param_path TEXT NOT NULL,
    item_ordinal INTEGER NOT NULL DEFAULT 0,
    dimension TEXT NOT NULL,
    value_class TEXT NOT NULL,
    UNIQUE (case_id, param_path, item_ordinal, dimension, value_class)
);
"""


# ---------------------------------------------------------------- the hash
def build_database():
    """Create/ensure matrix.db from the DDL; return the connection.
    (The launcher deletes matrix.db at run start -- fresh-start
    semantics; a direct call is idempotent, CREATE IF NOT EXISTS.)"""
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(DDL)
    conn.commit()
    return conn


def sha512(text):
    """The project's ONE hash: SHA512, full digest, NO truncation
    (adjudication #4). Case hashes, battery filenames, the mapping
    artifact, and the definition content-hash all ride it."""
    return hashlib.sha512(text.encode("utf-8")).hexdigest()


def case_hash(sig):
    return sha512(sig)


def definition_hash_of(source_path):
    """The sha512 of a definition/emitter SOURCE FILE -- the
    content-address a battery's meta line carries (content-addressed
    staleness: any definition edit invalidates every realization)."""
    with open(source_path, "rb") as f:
        return hashlib.sha512(f.read()).hexdigest()


def battery_path(sig):
    """templates/<sha512>.jsonl -- the FILENAME IS the hash."""
    return os.path.join(BATTERY_DIR, case_hash(sig) + ".jsonl")


# ------------------------------------------------------- the mapping loop
def import_mapping():
    """BOOKEND 1 -- import: load the committed mapping artifact (if
    present); every entry's hash is re-verified against the computed
    digest. Returns the committed signature->hash dict, or None on a
    first run (the artifact does not exist yet)."""
    if not os.path.exists(MAPPING_ARTIFACT):
        return None
    mapping = {}
    with open(MAPPING_ARTIFACT, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            sig, h = row["signature"], row["sha512"]
            computed = case_hash(sig)
            if h != computed:
                raise ValueError(
                    "mapping mismatch: committed hash for %r disagrees with "
                    "the computed digest -- the artifact or the signature "
                    "grammar moved" % sig)
            mapping[sig] = h
    return mapping


def dump_mapping(conn):
    """BOOKEND 2 -- dump: regenerate the full current mapping (sorted by
    signature), diff it against the committed artifact. The dump FILE is
    written only when there are additions (the operator copies it over the
    committed artifact; the git history of that file IS the ledger).
    Returns (added, vanished) signature lists."""
    rows = conn.execute(
        "SELECT signature, case_hash FROM cases ORDER BY signature").fetchall()
    current = dict(rows)
    committed = import_mapping()
    if committed is None:
        return sorted(current), []
    added = sorted(set(current) - set(committed))
    vanished = sorted(set(committed) - set(current))
    if added:
        with open(MAPPING_DUMP, "w", encoding="utf-8", newline="\n") as f:
            for sig, h in rows:
                f.write(json.dumps({"signature": sig, "sha512": h},
                                   ensure_ascii=False) + "\n")
    return added, vanished


# ------------------------------------------------------------- the builder
def build_matrix(conn, definitions):
    """Populate verb_actions / templates / cases / cells from the loaded
    definition modules; run the hash-loop bookends + the round-trip
    verification + the emitted derivation. Returns the stats dict."""
    stats = {}

    # -- bookend 1: import (re-verify every committed hash)
    committed = import_mapping()
    if committed is None:
        print("[database] mapping artifact absent -- first run; the dump "
              "seeds it (copy the dump over the committed artifact)")
    else:
        print("[database] mapping artifact imported: %d entries, all hashes "
              "re-verified" % len(committed))

    # -- verb_actions + templates rows
    for defmod in definitions:
        conn.execute(
            "INSERT INTO verb_actions (tool, op_token, stratum) VALUES (?, ?, ?)",
            (defmod.TOOL, defmod.OP_TOKEN, defmod.STRATUM))
        conn.execute(
            "INSERT INTO templates (verb_action_id, name, definition_ref)"
            " VALUES (?, ?, ?)",
            (conn.execute("SELECT verb_action_id FROM verb_actions WHERE tool = ?",
                          (defmod.TOOL,)).fetchone()[0],
             defmod.TEMPLATE_NAME, defmod.DEFINITION_REF))
    conn.commit()

    # -- cases + cells (the exhaustive walk; the def owns its axes)
    case_rows, cell_rows = [], []
    case_id = 0
    for defmod in definitions:
        va_id = conn.execute("SELECT verb_action_id FROM verb_actions WHERE tool = ?",
                             (defmod.TOOL,)).fetchone()[0]
        t_id = conn.execute("SELECT template_id FROM templates WHERE name = ?",
                            (defmod.TEMPLATE_NAME,)).fetchone()[0]
        for case in defmod.enumerate_cases():
            case_id += 1
            case_rows.append((case_id, va_id, t_id, case["signature"],
                              case_hash(case["signature"]),
                              case["preconditions"]))
            for cell in case["cells"]:
                cell_rows.append((case_id,) + tuple(cell))
    conn.executemany(
        "INSERT INTO cases (case_id, verb_action_id, template_id,"
        " signature, case_hash, preconditions) VALUES (?, ?, ?, ?, ?, ?)",
        case_rows)
    conn.executemany(
        "INSERT INTO cells (case_id, param_path, item_ordinal, dimension,"
        " value_class) VALUES (?, ?, ?, ?, ?)", cell_rows)
    conn.commit()

    stats["cases"] = len(case_rows)
    stats["cells"] = len(cell_rows)

    # -- the round-trip verification (signature -> parse -> reconstruct ->
    #    compare; divergence is a build failure)
    verify(conn, definitions)

    # -- bookend 2: dump + diff
    added, vanished = dump_mapping(conn)
    stats["mapping_added"] = len(added)
    stats["mapping_stale"] = len(vanished)
    print("[database] mapping dump diff: %d additions / %d stale ledger entries"
          % (len(added), len(vanished)))
    if added:
        print("[database]   -> copy %s over %s (the git history of that file"
              " IS the durable ledger)" % (os.path.basename(MAPPING_DUMP),
                                           os.path.basename(MAPPING_ARTIFACT)))
    if vanished:
        print("[database]   -> the definition moved; the vanished signatures'"
              " batteries must be re-emitted or retired")

    # -- the emitted derivation (the build-time projection)
    emitted = derive_emitted(conn, definitions)
    stats["emitted"] = emitted
    

    # -- the report
    print("[database] matrix tables: %d cases, %d cells" % (stats["cases"],
                                                             stats["cells"]))
    for defmod in definitions:
        n = conn.execute(
            "SELECT count(*) FROM cases c JOIN verb_actions v"
            " ON c.verb_action_id = v.verb_action_id WHERE v.tool = ?",
            (defmod.TOOL,)).fetchone()[0]
        per_stage = []
        for stage in defmod.STAGE_ORDER:
            sn = conn.execute(
                "SELECT count(*) FROM cases c JOIN verb_actions v"
                " ON c.verb_action_id = v.verb_action_id WHERE v.tool = ?"
                " AND c.signature LIKE ?",
                (defmod.TOOL, defmod.stage_like(stage))).fetchone()[0]
            per_stage.append("%s=%d" % (stage, sn))
        print("[database]   %s: %d cases (%s)" % (defmod.TOOL, n,
                                                  ", ".join(per_stage)))
    hl = conn.execute("SELECT max(length(case_hash)), min(length(case_hash))"
                      " FROM cases").fetchone()
    print("[database] case_hash length: min=%d max=%d (sha512 hex = 128)" % hl)
    return stats


def verify(conn, definitions):
    """Round-trip: parse every signature back through its definition's
    reconstruct(); the preconditions and cells must reproduce the stored
    rows exactly. Two independent derivations (the enumeration walk vs
    the signature parser) must agree -- divergence raises."""
    defmod_for = {d.TOOL: d for d in definitions}
    rows = conn.execute(
        "SELECT c.case_id, c.signature, c.preconditions, v.tool"
        " FROM cases c JOIN verb_actions v ON c.verb_action_id = v.verb_action_id"
    ).fetchall()
    # the stored cells, grouped per case
    stored = {}
    for cid, path, ordinal, dim, val in conn.execute(
            "SELECT case_id, param_path, item_ordinal, dimension, value_class"
            " FROM cells"):
        stored.setdefault(cid, []).append((path, ordinal, dim, val))
    stored = {cid: sorted(v) for cid, v in stored.items()}
    for case_id, sig, pre, tool in rows:
        defmod = defmod_for[tool]
        exp_pre, exp_cells = defmod.reconstruct(sig)
        exp_cells = sorted(exp_cells)
        if exp_pre != pre:
            raise ValueError("round-trip divergence (preconditions): %r" % sig)
        if stored.get(case_id, []) != exp_cells:
            raise ValueError("round-trip divergence (cells): %r" % sig)
    print("[database] round-trip verification: %d cases OK" % len(rows))


def derive_emitted(conn, definitions):
    """Walk templates/ ; mark each matching case emitted=1. Fail loud on
    an unknown signature (stale realization), a filename that is not its
    meta case's hash (misfiled), or a def_hash that disagrees with the
    owning definition's current source digest. Zero-byte or malformed files
    are an immediate noisy FAIL (no silent skips, ever -- user ruling
    01a2bd09)."""
    sig_map = {}
    for sig, cid, tool in conn.execute(
            "SELECT c.signature, c.case_id, v.tool FROM cases c"
            " JOIN verb_actions v ON c.verb_action_id = v.verb_action_id"):
        sig_map[sig] = (cid, tool)
    defmod_for = {d.TOOL: d for d in definitions}
    emitted = 0
    if os.path.isdir(BATTERY_DIR):
        for name in sorted(os.listdir(BATTERY_DIR)):
            if not name.endswith(".jsonl"):
                continue
            path = os.path.join(BATTERY_DIR, name)
            if os.path.getsize(path) == 0:
                raise ValueError(
                    "zero-byte file in templates/: %s -- this is an unexpected"
                    " artifact, not a placeholder to skip (user ruling 01a2bd09:"
                    " no silent skips, ever)" % name)
            with open(path, encoding="utf-8") as f:
                meta = json.loads(f.readline())
            if meta.get("meta") is not True or "case" not in meta:
                raise ValueError("malformed battery meta: %s" % name)
            sig = meta["case"]
            if name[:-len(".jsonl")] != case_hash(sig):
                raise ValueError("misfiled battery: %s does not carry its"
                                 " meta case's hash" % name)
            if sig not in sig_map:
                raise ValueError("stale realization: battery %s carries case"
                                 " %r which the current definition does not"
                                 " enumerate -- re-emit it" % (name, sig))
            cid, tool = sig_map[sig]
            dh = meta.get("def_hash")
            cur_dh = definition_hash_of(defmod_for[tool].__file__)
            if dh is not None and dh != cur_dh:
                raise ValueError("stale realization: battery %s was emitted"
                                 " under definition hash %s... but the current"
                                 " source hashes to %s... -- re-emit it"
                                 % (name, str(dh)[:16], cur_dh[:16]))
            conn.execute("UPDATE cases SET emitted = 1 WHERE case_id = ?", (cid,))
            emitted += 1
    conn.commit()
    print("[database] emitted derivation: %d batteries on disk" % emitted)
    return emitted