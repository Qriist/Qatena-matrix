"""Routing surface for the phase-4 MCP orchestration.

The orchestrator modules live in src/orchestrators/ -- as-needed,
depending on how complex the orchestration side gets. The orchestrators
fire the MCP calls against the Qatena server (building the simulation
vambrace), consuming the emitted batteries and the corpus iterators
(src/corpus_iterator.py). Generate.py goes through this module to reach
them.

THE ENTRY POINTS (the loader validates the interface -- fail loud,
never default; the modules load under prefixed names from their file
paths, the permutation_defs.py pattern):

  dry_run(conn, seed, definitions)
      the capacity-measurement walk (orchestrators/dry_run.py): phases
      3+4 in memory, the iterators execute legitimately, the content
      discarded; EXHAUSTED is the expected signal, surfaced as the
      acquisition gauge.

  run_with_halving(conn, seed, definitions, cap, reset_fn)
      the phase-4 POC runner (orchestrators/runner.py): the simulation
      vambrace (its OWN armory -- NEVER the default), the batteries
      replayed through the verbs, the cap bounding the emits per run,
      and the halving loop on EXHAUSTED (the user's policy: "if it
      raises EXHAUSTED you can halve the cap until it doesn't" -- every
      halving logged, never silent; the run that completes without
      EXHAUSTED is the POC result). reset_fn is the LAUNCHER's corpus
      reset callback (the phases compose through arguments -- the
      runner never imports phase 2).
"""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ORCH_DIR = os.path.join(HERE, "orchestrators")

_INTERFACE = {
    "dry_run": ("run",),
    "runner": ("run_with_halving",),
}


def list_orchestrators():
    """The orchestrator module names (without .py), sorted."""
    return sorted(f[:-3] for f in os.listdir(ORCH_DIR)
                  if f.endswith(".py") and not f.startswith("_")
                  and not f.startswith("__"))


def load(name):
    """Load one orchestrator module by file name; validate the
    interface (the declared entry-point callables -- fail loud)."""
    import sys
    # the sibling modules import each other bare (the token_resolution
    # convention); the folder joins the path once, at load time
    if ORCH_DIR not in sys.path:
        sys.path.insert(0, ORCH_DIR)
    path = os.path.join(ORCH_DIR, name + ".py")
    if not os.path.exists(path):
        raise FileNotFoundError("no orchestrator module: %r" % name)
    spec = importlib.util.spec_from_file_location(
        "qmatrix_orchestrator_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for member in _INTERFACE.get(name, ()):
        if not callable(getattr(mod, member, None)):
            raise ValueError("orchestrator %r missing interface"
                             " function: %s" % (name, member))
    return mod


def dry_run(conn, seed, definitions):
    """Phase entry: the dry-run walk (see the module docstring)."""
    mod = load("dry_run")
    return mod.run(conn, seed, definitions)


def run_with_halving(conn, seed, definitions, cap, reset_fn):
    """Phase entry: the POC runner with the halving loop (see the
    module docstring)."""
    mod = load("runner")
    return mod.run_with_halving(conn, seed, definitions, cap, reset_fn)