"""src/orchestrators/recording_check.py -- objective 4: the RECORDING
VERIFICATION, POC-grade (NOT the full oracle -- the contextless loop is
the NONNEGOTIABLE validation that comes LATER, not this). After the
runner's attempt (the server closed, the files final), spot-check the
simulation pair:

  - the history row count per op token (the recording layer's claim:
    identity rows + the family rows per the settled footprints) -- the
    sidecar's history joined to the seeded historical_ops register;
  - the family-row spot checks (the argument tables + the content
    families the chain_put batteries exercise: chains, intentions,
    rulings, the membership map, the ruling admin log; the blade
    argument tables ride only if blades are exercised -- chain_put
    does not touch them);
  - the round-trip sanity, LIGHT TOUCH: the 1:1 mirror invariant
    (every sidecar history row has its history_refs mirror in the live
    db -- the standing rule: the same set in both files, never out of
    sync) + the live entity counts beside the call counts.

Read-only against both dbs (mode=ro). The numbers are recorded (printed
+ returned); nothing here fails the run -- it is a measurement surface.
"""
import os
import sqlite3

# the family tables the chain_put batteries exercise (the sidecar)
FAMILY_TABLES = (
    "historical_chains",
    "historical_intentions",
    "historical_chain_intention_map",
    "historical_rulings",
    "historical_ruling_admin",
)

# the live tables whose counts ride beside the call counts
LIVE_TABLES = ("chains", "intentions", "chain_intention_map", "rulings")


def _ro(path):
    return sqlite3.connect("file:%s?mode=ro" % path.replace("\\", "/"),
                           uri=True)


def _count(conn, table):
    try:
        return conn.execute("SELECT COUNT(*) FROM %s" % table).fetchone()[0]
    except sqlite3.OperationalError:
        return None  # the table is absent in this shape -- reported, not fatal


def check(sim_db, sim_history, run_result):
    """The spot-check; prints the numbers and returns the stats dict."""
    hist = _ro(sim_history)
    live = _ro(sim_db)
    try:
        stats = {}

        # -- the history rows per op token (the register join)
        rows = hist.execute(
            "SELECT o.op_class || ' / ' || o.op_action"
            " || CASE WHEN o.op_qualifier = '' THEN ''"
            "    ELSE ' / ' || o.op_qualifier END AS token, COUNT(*)"
            " FROM history h JOIN historical_ops o"
            " ON h.op_id = o.op_id GROUP BY 1 ORDER BY 1").fetchall()
        stats["op_tokens"] = dict(rows)
        stats["history_total"] = _count(hist, "history")
        stats["genesis"] = _count(hist, "genesis")
        stats["vambrace_ops"] = _count(hist, "historical_vambrace_ops")

        # -- the family rows
        stats["family"] = {t: _count(hist, t) for t in FAMILY_TABLES}

        # -- the live entity counts + the mirror invariant
        stats["live"] = {t: _count(live, t) for t in LIVE_TABLES}
        stats["history_refs"] = _count(live, "history_refs")
        stats["mirror_invariant"] = (
            stats["history_total"] == stats["history_refs"])

        print("[recording] spot-check (POC grade):")
        print("[recording]   history rows per op token:")
        for token, n in rows:
            print("[recording]     %-40s %d" % (token, n))
        print("[recording]   history total: %d (genesis: %d,"
              " vambrace_ops: %d)"
              % (stats["history_total"], stats["genesis"],
                 stats["vambrace_ops"]))
        print("[recording]   family rows: %s" % stats["family"])
        print("[recording]   live entities: %s" % stats["live"])
        print("[recording]   mirror invariant (history == history_refs):"
              " %s (%d == %d)"
              % (stats["mirror_invariant"], stats["history_total"],
                 stats["history_refs"]))
        print("[recording]   the run: batteries %d, steps ok %d,"
              " failed %d" % (run_result["batteries"],
                              run_result["steps_ok"],
                              run_result["steps_failed"]))
        return stats
    finally:
        hist.close()
        live.close()