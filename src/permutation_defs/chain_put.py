"""chain_put permutation definition -- the HAND-AUTHORED SEMANTIC CORE
(productionized from the iteration-03 prototype; scratch/matrix/
prototype/chain_put_template.py).

This is the committed-source artifact of the hybrid enumeration strategy:
the per-verb definition carries the semantic rules (value classes, validity
filters, precondition derivation, signature grammar); the builder (phase 1,
src/database.py) does the mechanical expansion walk. Invalid cells are NEVER
enumerated -- exclusion is encoded as per-addressing-class validity filters
below (valid-only by construction).

DEFINITION INTERFACE (the contract src/permutation_defs.py validates and
src/database.py + src/emitters.py consume):
  identity:   TOOL, OP_TOKEN, TEMPLATE_NAME, DEFINITION_REF, STRATUM
  staging:    STAGE_ORDER (ordered stage keys), stage_of(sig),
              stage_like(stage) (the SQL LIKE pattern for the stage)
  enumeration: enumerate_cases() -> dicts {signature, preconditions,
              stage, cells [(param_path, item_ordinal, dimension,
              value_class), ...]}  -- deterministic order
  grammar:    parse_signature(sig) -> (addr, i_tokens, r_tokens)
  round-trip: reconstruct(sig) -> (preconditions, cells)  -- the parser
              path; independent of the enumeration walk (the builder's
              verification demands the two agree)
  lookup:     token_dims(token, classes)
  pins:       PINS -- the template-level pins keyed by signature
              (adjudication #6: expected recording outcomes live HERE,
              in the committed source, never in the db or the JSONL).
              EMPTY SEAM: no pins authored yet (per-signature pin
              authoring is future work; the structure + placement are
              settled).

Keying decisions embodied here (iteration-02 report; ADJUDICATIONS settled
in iteration 03 -- the user confirmed all of them, do NOT re-litigate):
  - The matrix keys at the UNQUALIFIED op token (the caller's interaction
    surface: tool `chain_put` == op token `chain / put`). Qualifiers are
    recording-layer derivations, never matrix dimensions.
  - Signatures permute the ENTIRE valid space at ITEM-LEVEL class
    granularity: the B1/B2a/B2b/B3/B4 spread lives in distinct signatures
    (user correction, branch note 01a2b7a2-2df4).
  - ADJUDICATION #1 (settled): the case count is EXHAUSTIVE -- the full
    cross-product (58,380) stands as the contract; the reductions (the
    fresh-ruling 4->2 collapse) and covering-array sampling are REJECTED.
    Emission is STAGED (the stages = the addressing classes).
  - ADJUDICATION #2 (settled): ALL FIVE granularity collapses CONFIRMED
    (the notes below stand as written; NO class splits).
  - ADJUDICATION #3 (settled): array items are enumerated as MULTISETS
    (order-insensitive) -- CONFIRMED; no order-permutation pass.
  - ADJUDICATION #5 (settled): the cells stay as the derived projection;
    the round-trip verification (reconstruct vs the enumeration walk)
    neutralizes the divergence risk.
  - ADJUDICATION #6 (settled): pins live at the template level keyed by
    signature -- the PINS seam below.
  - Omission (=0) is the zero cardinality per the settled permutation
    rule (1/2/3 items + omission); an empty array [] is recording-
    equivalent to omission and is NOT a separate class (adjudication
    #2, collapse 5 -- confirmed).
"""
from itertools import combinations_with_replacement

TOOL = "chain_put"
OP_TOKEN = "chain / put"
TEMPLATE_NAME = "chain_put.v1"
DEFINITION_REF = "src/permutation_defs/chain_put.py"
# the stratum seam (flagged, not designed): chain_put's target space is
# chains -- the title-draw stratum 'C'. Nullable; resolution is phase 4.
STRATUM = "C"

# the template-level pins keyed by signature (adjudication #6). EMPTY SEAM:
# the placement + shape are settled; no pins authored yet.
PINS = {}

# ---------------------------------------------------------------- addressing
# The five VALID addressing combinations of chain_put (the invalid ones --
# no addressing at all, unresolvable chain_id, rename-to-taken-name -- are
# excluded by construction, never enumerated).
ADDR_CLASSES = ["fresh", "by-alias", "by-id", "by-id-same", "rename"]

# the staging: a stage = one addressing class (the precondition-
# homogeneous slices; fresh needs no chain setup). Fresh first.
STAGE_ORDER = list(ADDR_CLASSES)

# ---------------------------------------------------------------- intention
# Per-item classes. Dimensions: name (new/existing), na (no_autolink face),
# map (membership face). A `new` item's membership is ALWAYS fresh (a fresh
# chain cannot pre-hold a fresh intention); the map dimension is only
# carried on existing items.
#
# Granularity collapses (adjudication #2 -- CONFIRMED):
#   - na omitted == na explicit-0 on a fresh mint (identical post-image).
#   - on existing items, "supply the current value" == "omit" (identical
#     recording: entity-silent); the face is `na=sil`, the input variant
#     (omit vs supply-same) is an emitter choice.
INTENTION_CLASSES = [
    ("new:na=0",         [("name", "new"), ("na", "0")]),
    ("new:na=1",         [("name", "new"), ("na", "1")]),
    ("ex:na=sil:map=f",  [("name", "existing"), ("na", "silent"), ("map", "fresh")]),
    ("ex:na=sil:map=p",  [("name", "existing"), ("na", "silent"), ("map", "pre")]),
    ("ex:na=flip:map=f", [("name", "existing"), ("na", "flip"), ("map", "fresh")]),
    ("ex:na=flip:map=p", [("name", "existing"), ("na", "flip"), ("map", "pre")]),
]

# ----------------------------------------------------------------- rulings
# Per-entry classes. Dimensions: name (new/existing), then for fresh
# entries the content-field presence (state/body: omitted/explicit,
# omitted/string -- the B1 sub-shapes), for existing entries the two
# ORTHOGONAL FACES that produce the B-spread:
#   content: chg (a state/body change is supplied) | sil (nothing changes)
#   edge:    f  (the host edge is fresh -> a parent-gain) | p (pre-exists)
# The B1-B4 spread falls out: B1 = the four `new` classes; B2a = chg+f;
# B2b = chg+p; B3 = sil+f (the uniform-shape fix's parent claim);
# B4 = sil+p (the deduped idempotent upsert, zero rows).
#
# Granularity collapses (adjudication #2 -- CONFIRMED):
#   - WHICH field changes (state-only / body-only / both) collapses to
#     content=chg (identical recording footprint; the concrete values are
#     emitter draws, cycled for register coverage -- the which-field face
#     is the emitter's cycling job).
#   - body explicit-null is NOT a class: the schema is type:string; a
#     null collapses at the transport (the null-collapse bug, goose#14140
#     -- a transport concern, not a matrix dimension).
RULING_CLASSES = [
    ("new:st=omit:bod=omit", [("name", "new"), ("state", "omitted"), ("body", "omitted")]),
    ("new:st=omit:bod=str",  [("name", "new"), ("state", "omitted"), ("body", "string")]),
    ("new:st=exp:bod=omit",  [("name", "new"), ("state", "explicit"), ("body", "omitted")]),
    ("new:st=exp:bod=str",   [("name", "new"), ("state", "explicit"), ("body", "string")]),
    ("ex:cont=chg:edge=f",   [("name", "existing"), ("content", "changed"), ("edge", "fresh")]),
    ("ex:cont=chg:edge=p",   [("name", "existing"), ("content", "changed"), ("edge", "pre")]),
    ("ex:cont=sil:edge=f",   [("name", "existing"), ("content", "unchanged"), ("edge", "fresh")]),
    ("ex:cont=sil:edge=p",   [("name", "existing"), ("content", "unchanged"), ("edge", "pre")]),
]

# ------------------------------------------------------------- validity
# A fresh chain has NO prior memberships and NO prior ruled-at edges, so
# the `pre` faces are structurally impossible under addr=fresh -- those
# classes are filtered out before enumeration (valid-only by construction).
FRESH_EXCLUDED_I_DIMS = ("map", "pre")
FRESH_EXCLUDED_R_DIMS = ("edge", "pre")


def available_intention_classes(addr):
    if addr != "fresh":
        return INTENTION_CLASSES
    return [c for c in INTENTION_CLASSES
            if FRESH_EXCLUDED_I_DIMS not in c[1]]


def available_ruling_classes(addr):
    if addr != "fresh":
        return RULING_CLASSES
    return [c for c in RULING_CLASSES
            if FRESH_EXCLUDED_R_DIMS not in c[1]]


# ------------------------------------------------------------- signature
# Grammar:  chain_put|addr=<class>|I=<n>[<item-tokens>]|R=<n>[<item-tokens>]
#   - omission cardinality renders as `I=omit` / `R=omit` (presence is a
#     dimension: omitted = membership/rulings unchanged).
#   - item tokens are comma-joined in canonical multiset order
#     (combinations_with_replacement over the declared class order).
def signature(addr, i_tokens, r_tokens):
    seg = [TOOL, "addr=" + addr]
    seg.append("I=omit" if not i_tokens
               else "I=%d[%s]" % (len(i_tokens), ",".join(i_tokens)))
    seg.append("R=omit" if not r_tokens
               else "R=%d[%s]" % (len(r_tokens), ",".join(r_tokens)))
    return "|".join(seg)


# --------------------------------------------------------- preconditions
# The case-level tag: the canonical, sorted setup requirements the
# realization must establish before the target call. Derived from the item
# classes (deduped -- the tag is a REQUIREMENT SET, not a per-item list; N
# items needing `ruling-exists` still need the class of entity established
# N times, which is the SETUP's business, not the tag's).
def preconditions(addr, i_dims_list, r_dims_list):
    pre = set()
    if addr != "fresh":
        pre.add("chain-exists")
    for dims in i_dims_list:
        d = dict(dims)
        if d["name"] == "existing":
            pre.add("intention-exists")
            if d["na"] == "flip":
                pre.add("intention-flag-known")
            if d["map"] == "pre":
                pre.add("membership-preexists")
    for dims in r_dims_list:
        d = dict(dims)
        if d["name"] == "existing":
            pre.add("ruling-exists")
            if d["content"] == "changed":
                pre.add("ruling-content-known")
            if d["edge"] == "pre":
                pre.add("ruling-edge-preexists")
    return ";".join(sorted(pre))


# ------------------------------------------------------------------ cells
# The derived projection (adjudication #5): the parameter dimensions
# decomposing one case, item-level (item_ordinal: 0 = non-array axis,
# 1-based per array item).
def cells_for(addr, i_tokens, r_tokens):
    i_lookup = dict(INTENTION_CLASSES)
    r_lookup = dict(RULING_CLASSES)
    cells = [("addr", 0, "addr", addr)]
    for idx, t in enumerate(i_tokens, start=1):
        cells += [("intentions[]", idx, d, v) for d, v in i_lookup[t]]
    for idx, t in enumerate(r_tokens, start=1):
        cells += [("rulings[]", idx, d, v) for d, v in r_lookup[t]]
    return cells


# ------------------------------------------------------------- enumeration
def enumerate_cases():
    """Yield one dict per valid case: signature, preconditions, stage,
    and the cells. Deterministic order: addressing class order, then nI,
    then nR, then canonical multiset order.
    """
    for addr in ADDR_CLASSES:
        i_classes = available_intention_classes(addr)
        r_classes = available_ruling_classes(addr)
        for n_i in range(4):  # 0 = omission, 1, 2, 3 (the settled range)
            i_combos = ([()] if n_i == 0
                        else combinations_with_replacement(i_classes, n_i))
            for i_combo in i_combos:
                for n_r in range(4):
                    r_combos = ([()] if n_r == 0
                                else combinations_with_replacement(r_classes, n_r))
                    for r_combo in r_combos:
                        i_tokens = [c[0] for c in i_combo]
                        r_tokens = [c[0] for c in r_combo]
                        i_dims = [c[1] for c in i_combo]
                        r_dims = [c[1] for c in r_combo]
                        yield {
                            "signature": signature(addr, i_tokens, r_tokens),
                            "preconditions": preconditions(addr, i_dims, r_dims),
                            "stage": addr,
                            "cells": cells_for(addr, i_tokens, r_tokens),
                        }


# ------------------------------------------------------------- round-trip
def parse_signature(sig):
    """Parse a signature string back into (addr, i_tokens, r_tokens)."""
    parts = sig.split("|")
    assert parts[0] == TOOL, sig
    addr = None
    i_tokens, r_tokens = [], []
    for p in parts[1:]:
        k, v = p.split("=", 1)
        if k == "addr":
            addr = v
        elif k in ("I", "R"):
            if v == "omit":
                items = []
            else:
                n, rest = v.split("[", 1)
                assert rest.endswith("]"), sig
                items = rest[:-1].split(",")
                assert int(n) == len(items), sig
            if k == "I":
                i_tokens = items
            else:
                r_tokens = items
    assert addr in ADDR_CLASSES, sig
    return addr, i_tokens, r_tokens


def reconstruct(sig):
    """The parser path of the round-trip: from the signature ALONE,
    re-derive (preconditions, cells). Independent of the enumeration
    walk -- the builder's verification demands the two agree; divergence
    is a build failure."""
    addr, i_tokens, r_tokens = parse_signature(sig)
    i_lookup = dict(INTENTION_CLASSES)
    r_lookup = dict(RULING_CLASSES)
    i_dims = [token_dims(t, INTENTION_CLASSES) for t in i_tokens]
    r_dims = [token_dims(t, RULING_CLASSES) for t in r_tokens]
    pre = preconditions(addr, i_dims, r_dims)
    return pre, cells_for(addr, i_tokens, r_tokens)


def token_dims(token, classes):
    for t, dims in classes:
        if t == token:
            return dims
    raise KeyError("unknown item token: %r" % token)


# ---------------------------------------------------------------- staging
def stage_of(sig):
    """The stage of a signature = its addressing class."""
    part = sig.split("|")[1]
    k, v = part.split("=", 1)
    assert k == "addr", sig
    assert v in ADDR_CLASSES, sig
    return v


def stage_like(stage):
    """The SQL LIKE pattern selecting a stage's cases."""
    return TOOL + "|addr=" + stage + "|%"