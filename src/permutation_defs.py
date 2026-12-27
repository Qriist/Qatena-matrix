"""Routing surface for the permutation definitions (the phase-3 inputs).

The per-verb definition files live in src/permutation_defs/ -- one committed
module per verb, the hand-authored semantic core (parameter dimensions,
value classes, validity filters, signature grammar, template pins, the
stratum seam). Generate.py goes through this module to reach them.

DEFINITION INTERFACE (validated on load -- fail loud, never default):
  identity:    TOOL, OP_TOKEN, TEMPLATE_NAME, DEFINITION_REF, STRATUM
  staging:     STAGE_ORDER, stage_of(sig), stage_like(stage)
  enumeration: enumerate_cases() -> {signature, preconditions, stage, cells}
  grammar:     parse_signature(sig)
  round-trip:  reconstruct(sig) -> (preconditions, cells)
  lookup:      token_dims(token, classes)
  pins:        PINS (keyed by signature -- adjudication #6)

Modules load under prefixed names (qmatrix_def_<verb>) from their file
paths -- the routing directory and this surface share a base name without
collision (the regular module wins over the directory on import; the
definition files are never imported by bare name).
"""
import importlib.util
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DEFS_DIR = os.path.join(HERE, "permutation_defs")

_REQUIRED_ATTRS = ("TOOL", "OP_TOKEN", "TEMPLATE_NAME", "DEFINITION_REF",
                   "STRATUM", "STAGE_ORDER", "PINS")
_REQUIRED_FUNCS = ("enumerate_cases", "parse_signature", "reconstruct",
                   "stage_of", "stage_like", "token_dims")


def list_definitions():
    """The definition file names (without .py), sorted."""
    return sorted(f[:-3] for f in os.listdir(DEFS_DIR)
                  if f.endswith(".py") and not f.startswith("_"))


def load(name):
    """Load one definition module by file name; validate the interface
    (a missing attribute or function RAISES -- fail-closed)."""
    path = os.path.join(DEFS_DIR, name + ".py")
    if not os.path.exists(path):
        raise FileNotFoundError("no permutation definition: %r" % name)
    spec = importlib.util.spec_from_file_location("qmatrix_def_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for attr in _REQUIRED_ATTRS:
        if not hasattr(mod, attr):
            raise ValueError("definition %r missing interface member: %s"
                             % (name, attr))
    for fn in _REQUIRED_FUNCS:
        if not callable(getattr(mod, fn, None)):
            raise ValueError("definition %r missing interface function: %s"
                             % (name, fn))
    return mod


def load_all():
    """Load every definition file, in sorted order."""
    return [load(n) for n in list_definitions()]