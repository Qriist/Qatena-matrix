"""src/corpus_iterator.py -- the PHASE-4 content drawing functions:
the body draw and the title draw. The two contracts, settled in the
branch notes (01a2b846 body / 01a2b85c title), verbatim in behavior.

DISTINCT BY DESIGN: these functions are MODE-AGNOSTIC -- the primary
execution AND the dry run import them; they carry no mode logic and no
module-level state (the rng is constructed from the PASSED seed per
call -- the same seed + the same db state reproduces the same draws),
and they NEVER commit: the flips ride the CALLER's transaction cadence
(the relative few giant transactions -- frequency TBD -- are the
mode/orchestrator's concern, not the functions').

THE CONTRACTS:

  draw_body(conn, seed) -> {content, status, index}
    A seeded pick among the unused (used=0) bodies (the pool ordered by
    index; a fresh Random(seed) picks per call); the pick flips to
    used=1 in the caller's transaction (DRAW = CONSUMPTION). Status is
    "OK" at all times except the empty pool -> "EXHAUSTED" (content
    None). The index rides the return -- the title fallback's chunk
    derivation consumes it. A pure returner: the noisy layer is the
    orchestrator/mode that calls it.

  draw_title(conn, seed, stratum) -> {content, status}
    Works mostly like the body draw but takes the STRATUM FROM THE
    CALLER (one stratum per draw request; C/I/O/R validated -- a bad
    stratum RAISES, loudly). It does NOT surface EXHAUSTED
    immediately -- the exhaustion chain: title(stratum) exhausted ->
    call the body iterator -> body OK -> chunk the body content into
    equal-ish 1-5 WORD chunks (chunk size DERIVED PER SPLIT from the
    seed + the drawn row's index -- Random(f"{seed}:{index}"):
    deterministic per (seed, sentence), varying across sentences
    within a run; word boundaries; remainder to the last chunk) -> the
    chunks are added to the DB as however many UNUSED entries for that
    stratum
    (INSERT OR IGNORE -- the import-time dedupe culture) -> loop: draw
    again. The loop is defensive: a body draw can in theory return OK
    while producing ZERO new stratum entries (an empty or all-
    duplicate chunk set); the loop re-draws instead of assuming.
    Termination holds: every iteration consumes at most one body
    sentence; the pool is finite. Status: "OK" whenever content is
    returned; "EXHAUSTED" surfaces ONLY when the body iterator is
    exhausted (both pools dry -- the corpus-out signal survives the
    fallback chain). No cross-stratum borrowing (C empty does not raid
    I/O/R).

  THE DRY RUN uses these same functions and WILL see EXHAUSTED -- there
  it is the expected capacity-measurement signal; a FULL run should
  never encounter it (that is the dry run's pre-validation point).
"""
import random

# the chunk bounds (words) -- settled: equal-ish chunks between 1 and 5
# words long, the actual size DERIVED per split from the seed + the
# drawn row's index (user ruling 2026-12-27: "pull from the index")
CHUNK_MIN_WORDS = 1
CHUNK_MAX_WORDS = 5

# the strata (the round-robin cycle of the import; draws ask one)
STRATA = ("C", "I", "O", "R")


def _draw_unused(conn, table, seed, extra_where="", extra_args=()):
    """The shared draw mechanic: a seeded pick among the used=0 rows of
    `table` (the pool ordered by index), flipping the pick to used=1 in
    the caller's transaction. Returns (index, content), or None when the
    pool is empty. NO commit -- the cadence belongs to the caller. The
    index rides internally (the title fallback's chunk derivation needs
    it); the PUBLIC draw shapes stay {content, status}."""
    rows = conn.execute(
        f'SELECT "index", content FROM {table} '
        f"WHERE used = 0 {extra_where} ORDER BY \"index\"",
        extra_args).fetchall()
    if not rows:
        return None
    idx, content = rows[random.Random(seed).randrange(len(rows))]
    conn.execute(
        f'UPDATE {table} SET used = 1 WHERE "index" = ?', (idx,))
    return idx, content


def draw_body(conn, seed):
    """The body draw: {content, status, index} -- the index rides the
    return; the title fallback's chunk derivation consumes it."""
    drawn = _draw_unused(conn, "bodies", seed)
    if drawn is None:
        return {"content": None, "status": "EXHAUSTED", "index": None}
    return {"content": drawn[1], "status": "OK", "index": drawn[0]}


def _chunk(content, seed, row_index):
    """Split the body content into equal-ish 1-5 word chunks: word
    boundaries only, the remainder landing on the last chunk. The chunk
    size is DERIVED PER SPLIT from the seed + the drawn row's index
    (user ruling 2026-12-27: "pull from the index") --
    Random(f"{seed}:{row_index}") -- deterministic per (seed, sentence)
    and varying ACROSS sentences within a run; pure and order-free (no
    rng stream). An empty/whitespace-only content yields ZERO chunks
    (the defensive case the title loop handles)."""
    words = content.split()
    if not words:
        return []
    size = random.Random(f"{seed}:{row_index}").randrange(
        CHUNK_MIN_WORDS, CHUNK_MAX_WORDS + 1)
    return [" ".join(words[i:i + size])
            for i in range(0, len(words), size)]


def draw_title(conn, seed, stratum):
    """The title draw: {content, status} -- see the module docstring."""
    if stratum not in STRATA:
        raise ValueError(f"stratum {stratum!r} is not one of {STRATA}")
    while True:
        drawn = _draw_unused(conn, "titles", seed,
                             extra_where="AND strata = ?",
                             extra_args=(stratum,))
        if drawn is not None:
            return {"content": drawn[1], "status": "OK"}
        # the stratum pool is exhausted -- the body fallback; the body
        # return carries the index (the chunk derivation)
        body = draw_body(conn, seed)
        if body["status"] == "EXHAUSTED":
            # both pools dry: the corpus-out signal surfaces here
            return {"content": None, "status": "EXHAUSTED"}
        # body OK: chunk the sentence; the chunks join the stratum pool
        # as unused entries (INSERT OR IGNORE -- dedupe culture)
        chunks = _chunk(body["content"], seed, body["index"])
        conn.executemany(
            "INSERT OR IGNORE INTO titles (strata, content) VALUES (?, ?)",
            [(stratum, c) for c in chunks])
        # loop: draw again (defensive -- zero new entries re-draws;
        # termination holds: each iteration consumes <= 1 body sentence)