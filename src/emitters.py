"""Routing surface for the phase-3 templated verb emitters.

The emitter modules live in src/emitters/ -- one per verb, the REALIZATION
side: given a case signature, produce the per-case JSONL battery's step
lines (setup steps realizing the precondition tag + the target call last;
variable TOKENS, never content -- the token vocabulary is deferred; the
container shape per iteration-02 report 02). Generate.py goes through this
module to reach them.

THE SPLIT: this surface owns the MECHANICS -- the capped walk (cases with
emitted=0, stage order from the definition, case_id order within a stage),
the battery writing (templates/<sha512>.jsonl -- the filename IS the hash;
the meta line carries the definition's content-address), and the emitted
flag updates. The per-verb module owns the SEMANTICS: the emitter
interface is ONE function --

    realize(defmod, sig, case_id) -> [step, ...]

(pure: signature + the case's db id in, step lines out; case_id makes the
deterministic per-case choices -- e.g. the which-field face cycle for
content=chg entries -- stable across runs).

THE CAP: an artificial per-run limit on REALIZED batteries (the user's
POC policy -- default 1000, a launcher parameter). The ENUMERATION stays
exhaustive (the contract); the emission is staged -- each run realizes up
to the cap's cases and exits; the next run re-derives emitted from disk
and continues. (READING FLAGGED in report 04: the cap is per-run; a
campaign-total reading would make a re-run realize nothing new once the
total is reached -- a one-line budget change awaiting the user's word.)

Battery staleness: writing over an EXISTING battery RAISES (the walk
promises emitted=0 -- an existing file means disk/db drift; fail loud).
The def_hash staleness check rides the meta line (content-addressed:
any definition edit invalidates every realization -- derive_emitted in
src/database.py enforces it at the next build).
"""
import importlib.util
import json
import os

import database

HERE = os.path.dirname(os.path.abspath(__file__))
EMITTERS_DIR = os.path.join(HERE, "emitters")


def list_emitters():
    """The emitter file names (without .py), sorted."""
    return sorted(f[:-3] for f in os.listdir(EMITTERS_DIR)
                  if f.endswith(".py") and not f.startswith("_"))


def load_emitter(name):
    """Load one emitter module by file name; validate the interface."""
    path = os.path.join(EMITTERS_DIR, name + ".py")
    if not os.path.exists(path):
        raise FileNotFoundError("no emitter module: %r" % name)
    spec = importlib.util.spec_from_file_location("qmatrix_emitter_" + name,
                                                  path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not callable(getattr(mod, "realize", None)):
        raise ValueError("emitter %r missing interface function: realize"
                         % name)
    return mod


def write_battery(defmod, sig, steps):
    """Write one per-case JSONL battery: the meta line (self-describing;
    no timestamps -- determinism) + the step lines. The filename IS the
    case's full sha512. An existing file RAISES (drift -- fail loud)."""
    path = database.battery_path(sig)
    if os.path.exists(path):
        raise ValueError("battery already on disk for %r -- disk/db drift"
                         % sig)
    os.makedirs(database.BATTERY_DIR, exist_ok=True)
    meta = {"meta": True, "case": sig, "template": defmod.TEMPLATE_NAME,
            "def_hash": database.definition_hash_of(defmod.__file__),
            "steps": len(steps)}
    lines = [json.dumps(meta, ensure_ascii=False)]
    lines += [json.dumps(s, ensure_ascii=False) for s in steps]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return path


def run(conn, definitions, cap):
    """The capped realization walk, per definition. Returns the total
    realized count."""
    total = 0
    for defmod in definitions:
        try:
            emod = load_emitter(defmod.TOOL)
        except FileNotFoundError:
            print("[emitters] no emitter module for %r -- skipped"
                  % defmod.TOOL)
            continue
        rows = conn.execute(
            "SELECT c.case_id, c.signature FROM cases c"
            " JOIN verb_actions v ON c.verb_action_id = v.verb_action_id"
            " WHERE v.tool = ? AND c.emitted = 0 ORDER BY c.case_id",
            (defmod.TOOL,)).fetchall()
        by_stage = {}
        for cid, sig in rows:
            by_stage.setdefault(defmod.stage_of(sig), []).append((cid, sig))
        budget = cap
        per_stage = []
        realized = 0
        for stage in defmod.STAGE_ORDER:
            if budget <= 0:
                break
            chunk = by_stage.get(stage, [])[:budget]
            for cid, sig in chunk:
                steps = emod.realize(defmod, sig, cid)
                write_battery(defmod, sig, steps)
                conn.execute("UPDATE cases SET emitted = 1 WHERE case_id = ?",
                             (cid,))
                budget -= 1
                realized += 1
                total += 1
            if chunk:
                per_stage.append("%s=%d" % (stage, len(chunk)))
        conn.commit()
        print("[emitters] %s: realized %d (cap %d; stages: %s; unemitted"
              " remaining: %d)" % (defmod.TOOL, realized, cap,
                                   ", ".join(per_stage) or "-",
                                   len(rows) - realized))
    return total