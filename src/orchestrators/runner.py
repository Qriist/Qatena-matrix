"""src/orchestrators/runner.py -- PHASE 4's POC runner + the halving
loop. The mechanics:

  - the simulation vambrace gets its OWN armory (sim_armory/ under the
    matrix repo -- the server's QATENA_ARMORY points there; the DEFAULT
    armory is NEVER touched). The vambrace's files are the launcher's
    STALE_DB_FILES names at the repo root: equip's `path` parameter is
    <repo>/matrix_vambrace.db (absolute) -- the sidecar derives from the
    path's stem (<stem>.history.db, verified from the server's db.py),
    yielding matrix_vambrace.history.db: the launcher's names exactly.
    No mismatch between equip's path semantics and the stale-file names.
  - the armory registry (armory.db) rides the sim armory dir; the dir is
    wiped per attempt (fresh registry -- no saga conflicts across
    attempts; the runner passes no saga).
  - the batteries replay in the full run's order (the definition's stage
    order, case_id order within a stage), the first `cap` whose files
    exist on disk (the cap bounds the emits per run -- the per-run
    reading, report 04's flagged semantics).
  - token resolution rides the SHARED path (token_resolution) -- the
    dry run exercised exactly this; the state register is DISCOVERED
    from the live db at run time (discover_ruling_states -- the ordinal
    rule).
  - captures thread across steps (the emission-order principle holds
    structurally: the batteries' setup steps precede their references);
    a duplicate_name ToolError retries with a re-draw of the step's
    content tokens (the W3 safety net -- structurally the within-run
    pools make collisions impossible, but the net is cheap); any other
    tool error is logged + the battery skipped (the run continues; the
    errors are counted and surfaced).
  - EXHAUSTED (a corpus draw dry) stops the attempt and reports the
    position -- the halving loop's trigger.

THE HALVING LOOP (the user's policy, verbatim intent: "if it raises
EXHAUSTED you can halve the cap until it doesn't"): a run that meets
EXHAUSTED halves the cap and re-runs FROM FRESH START (the iterators'
used flags are within-run -- the launcher's reset callback returns the
corpus tables to their imported state; the designation rolls are seeded,
the re-import reproduces them exactly), recording each halving; the run
that completes without EXHAUSTED is the POC result. Halvings are logged,
never silent. A cap halved below 1 with exhaustion persisting is a loud
failure (the corpus cannot carry even one emit).
"""
import json
import os
import shutil
import sys

from database import battery_path

from token_resolution import (CorpusExhausted, TokenResolver,
                              discover_ruling_states)
from mcp_client import QatenaServer, ToolError

REPO = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

# the simulation pair: the launcher's STALE_DB_FILES names at the repo
# root (equip's path parameter yields exactly these -- the sidecar
# derives from the stem)
SIM_DB = os.path.join(REPO, "matrix_vambrace.db")
SIM_HISTORY = os.path.join(REPO, "matrix_vambrace.history.db")
SIM_ARMORY = os.path.join(REPO, "sim_armory")

# the duplicate_name retry budget (the W3 safety net)
RETRY_MAX = 5

# the commit cadence for the iterator flips (the within-run transaction
# cadence -- the relative few transactions; per-battery is the honest
# simple choice)
COMMIT_EVERY_BATTERY = True


def _tokens_in(value, out=None):
    """Collect the content-token strings (TITLE/BODY) inside an args
    structure (the duplicate_name retry re-draws exactly these)."""
    out = out if out is not None else []
    if isinstance(value, dict):
        for v in value.values():
            _tokens_in(v, out)
    elif isinstance(value, list):
        for v in value:
            _tokens_in(v, out)
    elif isinstance(value, str):
        if value.startswith("{{TITLE:") or value.startswith("{{BODY"):
            out.append(value)
    return out


def _fresh_sim():
    """Fresh simulation state per attempt: the sim armory dir wiped
    (the registry is fresh -- no saga conflicts) + the simulation pair
    removed (the launcher also removes them at run start; the halving
    attempts re-remove)."""
    shutil.rmtree(SIM_ARMORY, ignore_errors=True)
    for p in (SIM_DB, SIM_HISTORY,
              SIM_DB + "-wal", SIM_DB + "-shm",
              SIM_HISTORY + "-wal", SIM_HISTORY + "-shm"):
        if os.path.exists(p):
            os.remove(p)
    os.makedirs(SIM_ARMORY, exist_ok=True)


def _read_battery(path, sig):
    """The battery's step lines (the meta line verified: its case must
    be the signature the walk selected -- drift fails loud)."""
    with open(path, encoding="utf-8") as f:
        lines = [json.loads(l) for l in f if l.strip()]
    if not lines or not lines[0].get("meta"):
        raise ValueError("battery %s has no meta line" % path)
    if lines[0].get("case") != sig:
        raise ValueError("battery %s's meta case %r != the selected"
                         " signature" % (path, lines[0].get("case")))
    return lines[1:]


def _select_batteries(conn, definitions, cap):
    """The first `cap` batteries in the full run's walk order (the
    definition's stage order, case_id order within a stage) whose files
    exist on disk."""
    out = []
    for defmod in definitions:
        rows = conn.execute(
            "SELECT c.case_id, c.signature FROM cases c"
            " JOIN verb_actions v ON c.verb_action_id = v.verb_action_id"
            " WHERE v.tool = ? ORDER BY c.case_id",
            (defmod.TOOL,)).fetchall()
        by_stage = {}
        for cid, sig in rows:
            by_stage.setdefault(defmod.stage_of(sig), []).append((cid, sig))
        for stage in defmod.STAGE_ORDER:
            for cid, sig in by_stage.get(stage, []):
                path = battery_path(sig)
                if os.path.exists(path):
                    out.append((defmod, cid, sig, path))
                    if len(out) >= cap:
                        return out
    return out


def run(conn, seed, definitions, cap):
    """One attempt: the simulation vambrace equipped, the first `cap`
    batteries replayed. Returns the result dict (exhausted flag,
    position, counts)."""
    batteries = _select_batteries(conn, definitions, cap)
    print("[runner] attempt: %d batteries selected (cap %d)"
          % (len(batteries), cap))
    _fresh_sim()

    server = QatenaServer(SIM_ARMORY)
    info = server.start()
    print("[runner] server up: qatena %s (armory: %s)"
          % (info.get("version"), SIM_ARMORY))
    key = server.equip(SIM_DB)
    print("[runner] simulation vambrace equipped: %s" % key)
    state_values = discover_ruling_states(SIM_DB)
    print("[runner] the ruling_states register discovered at run time:"
          " %d values" % len(state_values))

    resolver = TokenResolver(conn, seed, state_values, vambrace_key=key)
    result = {
        "exhausted": False, "position": None,
        "batteries": len(batteries), "steps_ok": 0, "steps_failed": 0,
        "retries": 0, "batteries_failed": 0, "iterator_calls": None,
        "halvings": [],
    }

    try:
        for bi, (defmod, cid, sig, path) in enumerate(batteries, 1):
            steps = _read_battery(path, sig)
            memo = {}
            captures = {}
            for step in steps:
                args = step.get("args")
                if args is None:
                    continue
                # resolve (the shared path); exhaustion stops the attempt
                try:
                    resolved = resolver.resolve(args, captures, memo)
                except CorpusExhausted as e:
                    result["exhausted"] = True
                    result["position"] = {
                        "battery": bi, "case_id": cid, "signature": sig,
                        "step": step.get("step"), "tool": step.get("tool"),
                        "token": e.token, "iterator": e.iterator,
                        "stratum": e.stratum,
                    }
                    break
                # call (the duplicate_name retry re-draws the step's
                # content tokens -- the W3 safety net)
                payload = None
                for attempt in range(RETRY_MAX + 1):
                    try:
                        payload = server.call(step["tool"], resolved)
                        break
                    except ToolError as e:
                        if e.code != "duplicate_name" or attempt == RETRY_MAX:
                            result["steps_failed"] += 1
                            print("[runner] step failed (battery %d,"
                                  " case %d, step %s, %s): %s"
                                  % (bi, cid, step.get("step"),
                                     step.get("tool"), e))
                            break
                        # re-draw the step's content tokens + retry
                        result["retries"] += 1
                        for tok in _tokens_in(args):
                            memo.pop(tok, None)
                        resolved = resolver.resolve(args, captures, memo)
                if result["exhausted"]:
                    break
                if payload is None:
                    # the step failed: its captures never land; skip the
                    # rest of the battery (a later reference would be
                    # unresolved -- the emission order is the battery's
                    # contract, a failed step breaks it)
                    result["batteries_failed"] += 1
                    break
                # thread the captures (symbolic name -> response field)
                ok = True
                for sym, field in step.get("captures", {}).items():
                    if field not in payload:
                        result["steps_failed"] += 1
                        print("[runner] capture %r: field %r missing from"
                              " the response (battery %d, case %d)"
                              % (sym, field, bi, cid))
                        ok = False
                        break
                    captures[sym] = payload[field]
                if not ok:
                    result["batteries_failed"] += 1
                    break
                result["steps_ok"] += 1
            if COMMIT_EVERY_BATTERY:
                conn.commit()
            if result["exhausted"]:
                break
            if bi % 100 == 0:
                print("[runner]   %d / %d batteries" % (bi, len(batteries)))
    finally:
        server.close()

    result["iterator_calls"] = resolver.calls
    # the recording spot-check (objective 4 -- POC grade; after the
    # server closed, the files are final)
    import recording_check
    result["recording"] = recording_check.check(SIM_DB, SIM_HISTORY,
                                                result)
    _surface(result)
    return result


def run_with_halving(conn, seed, definitions, cap, reset_fn):
    """The halving loop: a run that meets EXHAUSTED halves the cap and
    re-runs from fresh start (the launcher's reset callback), recording
    each halving; the run that completes without EXHAUSTED is the POC
    result."""
    halvings = []
    while True:
        result = run(conn, seed, definitions, cap)
        if not result["exhausted"]:
            print("[runner] POC RESULT: the run completed without"
                  " exhaustion (cap %d; halvings so far: %s)"
                  % (cap, halvings or "none"))
            result["halvings"] = halvings
            return result
        pos = result["position"]
        print("[runner] ############################################################")
        print("[runner] EXHAUSTED at cap %d (battery %d, case %d,"
              " step %s, token %r -- %s draw%s dry)"
              % (cap, pos["battery"], pos["case_id"], pos["step"],
                 pos["token"], pos["iterator"],
                 (" " + pos["stratum"]) if pos["stratum"] else ""))
        print("[runner] ############################################################")
        halvings.append(cap)
        cap //= 2
        if cap < 1:
            print("[runner] LOUD FAILURE: the corpus cannot carry even a"
                  " single emit (every halving exhausted); the acquisition"
                  " gauge is the dry run's")
            result["halvings"] = halvings
            return result
        print("[runner] HALVING: cap %d -> %d (logged, never silent);"
              " re-running from fresh start" % (halvings[-1], cap))
        reset_fn()


def _surface(result):
    print("[runner] run summary: batteries %d (%d failed), steps ok %d"
          " (failed %d; duplicate retries %d)"
          % (result["batteries"], result["batteries_failed"],
             result["steps_ok"], result["steps_failed"],
             result["retries"]))
    calls = result["iterator_calls"]
    if calls:
        print("[runner] per-iterator call counts: title C=%d I=%d O=%d"
              " R=%d; body direct=%d"
              % (calls["title"]["C"], calls["title"]["I"],
                 calls["title"]["O"], calls["title"]["R"],
                 calls["body"]))