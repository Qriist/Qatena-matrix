"""src/orchestrators/dry_run.py -- PHASE 4's dry-run apparatus: the
capacity-measurement walk. Phases 3+4 run IN MEMORY (no simulation
vambrace, no MCP calls); the corpus iterators execute LEGITIMATELY (real
draws + real flips via src/corpus_iterator.py -- the used flags flip for
real within the run); the drawn content itself is DISCARDED.

THE WALK: every case of every definition, in the full run's order (the
definition's stage order, case_id order within a stage -- the same walk
the phase-3 emitter takes), realized in memory (the emitter's realize())
and resolved through the SHARED token-resolution path (the runner's own
path -- the dry run exercises exactly what the full run will exercise).
The walk tracks its position in the full run (which case / which stage /
which step) + the per-iterator(+stratum) call counts.

EXHAUSTED is the EXPECTED signal here (the settled design: "EXHAUSTED is
the expected signal in dry runs -- surface it, it is how capacity gets
measured; a FULL run should never meet it"). On the first exhausted draw
the walk STOPS, records the position, and surfaces the acquisition
gauge: demand vs unused-remaining per pool (titles per stratum, bodies),
the per-iterator call counts, the position reached. Never a hard
failure.

The state register: the dry run has no live db to discover from, so it
cycles a 2-value PLACEHOLDER (the values are irrelevant to the stats --
state cycling consumes no corpus pool; the pairing mechanics still
exercise). The full run discovers the real register (token_resolution.
discover_ruling_states).
"""
from corpus_iterator import STRATA

from token_resolution import (CorpusExhausted, TokenResolver,
                              DRYRUN_STATE_PLACEHOLDER)

# the synthetic vambrace key for the in-memory mode ({{VAMBRACE}} must
# resolve; no server validates it -- the content is discarded)
DRYRUN_VAMBRACE = "dry-run-vambrace"

# the commit cadence for the within-run flips (the relative few giant
# transactions -- frequency TBD per the settled note; every 100 cases is
# the honest simple choice for a one-book measurement run)
COMMIT_EVERY = 100


def _case_walk(conn, defmod):
    """The full-run walk order: the definition's stage order, case_id
    order within a stage -- the same query/order the phase-3 emitter's
    walk takes (over ALL cases, not just the unemitted: the dry run
    measures the FULL run's position)."""
    rows = conn.execute(
        "SELECT c.case_id, c.signature FROM cases c"
        " JOIN verb_actions v ON c.verb_action_id = v.verb_action_id"
        " WHERE v.tool = ? ORDER BY c.case_id",
        (defmod.TOOL,)).fetchall()
    by_stage = {}
    for cid, sig in rows:
        by_stage.setdefault(defmod.stage_of(sig), []).append((cid, sig))
    ordered = []
    for stage in defmod.STAGE_ORDER:
        ordered += [(stage, cid, sig) for cid, sig in by_stage.get(stage, [])]
    return ordered


def run(conn, seed, definitions):
    """The dry-run walk; returns the stats dict (and surfaces the
    acquisition gauge). One definition at a time (chain_put today); the
    walk stops at the FIRST exhausted draw anywhere."""
    import emitters  # the routing surface: realize() semantics (the
    # one-way layering dependency per report 04's W-I -- the dry run
    # consumes the emitters' realization, never duplicates it)

    stats = {
        "exhausted": False,
        "position": None,          # the case/stage/step reached
        "iterator_calls": None,    # per-iterator(+stratum) counts
        "pools": None,             # per-pool demand vs remaining
        "cases_walked": 0,
        "total_cases": 0,
    }
    resolver = None
    for defmod in definitions:
        emod = emitters.load_emitter(defmod.TOOL)
        walk = _case_walk(conn, defmod)
        stats["total_cases"] += len(walk)
        resolver = TokenResolver(conn, seed, DRYRUN_STATE_PLACEHOLDER,
                                 vambrace_key=DRYRUN_VAMBRACE)
        stopped = False
        for seq, (stage, cid, sig) in enumerate(walk, 1):
            steps = emod.realize(defmod, sig, cid)
            memo = {}
            captures = {}
            try:
                for step in steps:
                    captures.update(
                        _resolve_step(step, resolver, captures, memo))
            except CorpusExhausted as e:
                stats["exhausted"] = True
                stats["position"] = {
                    "case_seq": seq, "case_id": cid, "signature": sig,
                    "stage": stage, "step": step.get("step"),
                    "tool": step.get("tool"), "token": e.token,
                    "iterator": e.iterator, "stratum": e.stratum,
                }
                stopped = True
                break
            stats["cases_walked"] += 1
            if seq % COMMIT_EVERY == 0:
                conn.commit()
        if stopped:
            break

    conn.commit()
    stats["iterator_calls"] = resolver.calls if resolver else None
    stats["pools"] = _pool_stats(conn)
    _surface(stats)
    return stats


def _resolve_step(step, resolver, captures, memo):
    """Resolve one step's args (the captures of its response ride the
    step's captures map -- the runner threads them the same way; here
    the captures resolve to placeholder values since no server runs)."""
    if "args" in step:
        step["_resolved_args"] = resolver.resolve(step["args"], captures,
                                                  memo)
    # the capture map: symbolic name -> response field. No server, so
    # the runner-side capture values never exist; thread placeholders so
    # later references resolve (the resolution MECHANICS -- the lookup,
    # the ordering -- are what the dry run exercises).
    out = {}
    for sym in step.get("captures", {}):
        out[sym] = "<capture:%s>" % sym
    return out


def _pool_stats(conn):
    """The acquisition gauge's supply side: per pool (titles per stratum,
    bodies) the totals, the used counts (the real flips this walk
    consumed) and the unused remaining."""
    pools = {}
    for s in STRATA:
        total, used = conn.execute(
            'SELECT COUNT(*), COALESCE(SUM(used), 0) FROM titles'
            " WHERE strata = ?", (s,)).fetchone()
        pools["titles/" + s] = {"total": total, "used": used,
                                "unused": total - used}
    total, used = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(used), 0) FROM bodies").fetchone()
    pools["bodies"] = {"total": total, "used": used, "unused": total - used}
    return pools


def _surface(stats):
    """The end-of-run surface: the position reached, the per-iterator
    counts, the demand-vs-remaining gauge, and the EXHAUSTED signal
    PROMINENTLY (it is the capacity measurement, never a failure)."""
    print("[dry-run] cases walked: %d / %d (the full enumeration)"
          % (stats["cases_walked"], stats["total_cases"]))
    calls = stats["iterator_calls"]
    if calls:
        print("[dry-run] per-iterator call counts:")
        for s in STRATA:
            print("[dry-run]   draw_title(%s): %d" % (s, calls["title"][s]))
        print("[dry-run]   draw_body (direct): %d" % calls["body"])
    pools = stats["pools"]
    if pools:
        print("[dry-run] pools (total / used / unused-remaining):")
        for name in sorted(pools):
            p = pools[name]
            print("[dry-run]   %-10s %6d / %6d / %6d"
                  % (name, p["total"], p["used"], p["unused"]))
    pos = stats["position"]
    if stats["exhausted"]:
        print("[dry-run] ==========================================================")
        print("[dry-run] EXHAUSTED -- the expected dry-run signal (the"
              " capacity measurement; a FULL run should never meet it)")
        print("[dry-run]   position reached: case #%d of %d (stage=%s,"
              " case_id=%d)" % (pos["case_seq"], stats["total_cases"],
                                pos["stage"], pos["case_id"]))
        print("[dry-run]   signature: %s" % pos["signature"])
        print("[dry-run]   at step %s (%s), token %r -- %s draw%s dry"
              % (pos["step"], pos["tool"], pos["token"], pos["iterator"],
                 (" " + pos["stratum"]) if pos["stratum"] else ""))
        print("[dry-run] ==========================================================")
    else:
        print("[dry-run] the full walk completed WITHOUT exhaustion"
              " (the corpus covers the entire enumeration)")