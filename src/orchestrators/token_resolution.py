"""src/orchestrators/token_resolution.py -- PHASE 4: the token-resolution
mechanics, SHARED between the dry run and the full runner (the iterators
are the shared consumer; the resolution path is identical in both modes --
the dry run exercises exactly what the runner will exercise, per the
dry-run design: the iterators execute LEGITIMATELY, the drawn content is
discarded).

THE TOKEN CONVENTION (the emitter's illustrative convention, recorded at
the head of src/emitters/chain_put.py -- the token vocabulary itself is
DEFERRED per the settled constraint; these are the symbols the phase-4
runner resolves):

  {{VAMBRACE}}          the simulation vambrace key (equip's return).
  {{TITLE:<S>...}}      a title draw; S = the stratum letter (C/I/O/R),
                        any suffix distinguishes the slot (_NEW, the 1-based
                        array positions, _AUX). The stratum seam: the
                        definition's target space (chain_put -> 'C') + the
                        token's own letter. Each DISTINCT token string draws
                        ONCE per battery (memoized -- the same token in a
                        setup step and the target denotes the SAME entity,
                        e.g. the host chain's name).
  {{STATE}} / {{STATE0}}  the ruling-state cycle values. The register's
                        values are DISCOVERED at run time (the ordinal
                        rule -- never hard-coded); the cycling counter is
                        deterministic over the resolution sequence.
                        STATE0 (the setup-known current value) pairs with
                        the NEXT plain STATE draw (the target's changed
                        value) -- FIFO pairing, so multi-entry batteries
                        pair per-entry; the paired draw is guaranteed
                        DIFFERENT from its STATE0 (a same-value supply
                        would no-op the chg face -- a coverage hole).
  {{BODY<k>}} / {{BODY0}}  body draws (corpus iterator; the pool's
                        used-flags make every draw's content distinct
                        within a run -- no pairing needed for chg bodies).
  {{<NAME>:...}}        a capture reference (setup steps declare captures;
                        the runner threads them; a reference never
                        precedes its referent -- the emission-order
                        principle holds structurally).

THE EXHAUSTION SIGNAL: a corpus draw returning EXHAUSTED raises
CorpusExhausted (carrying the iterator, the stratum, the token). The
dry run treats it as the EXPECTED capacity-measurement signal (stops the
walk, records the position, surfaces the stats); the runner treats it as
the halving trigger. Neither is a hard failure in its own mode.

W3 (the collision policy) note: within a single run, drawn titles can
never collide -- each pool's used-flags make every draw's content unique
within its stratum, and the fallback chunks join via INSERT OR IGNORE
(the dedupe culture), so uniqueness is guaranteed by construction. A
duplicate_name therefore cannot originate from the draws; if one ever
reaches Qatena it means the TEMPLATING sent wrong content upstream (a
mixed or wrong-stratum token) -- a generator flaw, not a draw collision.
The runner treats duplicate_name as an immediate loud HALT on that basis
(the run's output is untrustworthy), never a retry.
"""
import re

from corpus_iterator import draw_body, draw_title, STRATA

# the token shapes (the emitter's illustrative convention)
RE_TITLE = re.compile(r"^\{\{TITLE:([CIOR])([^}]*)\}\}$")
RE_TOKEN = re.compile(r"^\{\{([^{}]+)\}\}$")

# the dry run's placeholder state register: the VALUES are irrelevant to
# dry-run stats (state cycling consumes no corpus pool), but the pairing
# mechanics need a register of >= 2 values to exercise. The FULL run
# discovers the real register from the live db (discover_ruling_states).
DRYRUN_STATE_PLACEHOLDER = ["state-a", "state-b"]


class CorpusExhausted(Exception):
    """The capacity signal: a corpus pool (with its fallback chain) is
    dry. The dry run measures with it; the runner halves with it."""

    def __init__(self, iterator, stratum, token):
        self.iterator = iterator      # "title" or "body"
        self.stratum = stratum        # the stratum asked (title draws)
        self.token = token
        super().__init__(
            "EXHAUSTED: %s draw%s returned EXHAUSTED at token %r"
            % (iterator, (" " + stratum) if stratum else "", token))


def discover_ruling_states(db_path):
    """The ruling_states register's values, DISCOVERED at run time from
    the live db (the ordinal rule: never hard-coded; the seed order is
    the cycle's sequence -- order is a cycling convenience, never a
    correctness claim). Read-only connection. Raises on a register
    smaller than 2 (the pairing mechanics need it)."""
    import sqlite3
    conn = sqlite3.connect("file:%s?mode=ro" % db_path.replace("\\", "/"),
                           uri=True)
    try:
        rows = conn.execute("SELECT ruling_state FROM ruling_states"
                            ).fetchall()
    finally:
        conn.close()
    values = [r[0] for r in rows]
    if len(values) < 2:
        raise ValueError("the ruling_states register must carry at least"
                         " 2 values for the chg pairing; found %d"
                         % len(values))
    return values


class StateCycler:
    """The state-register value cycle (wrinkle W-J): a deterministic
    counter over the resolution sequence drives the values; STATE0
    (setup-known) draws push onto a FIFO queue, and the next plain STATE
    draw pops its pairing reference and is guaranteed to differ from it
    (a same-value supply would no-op the change face). Plain STATE draws
    with no pending pair just take the next cycle value."""

    def __init__(self, values):
        if not values or len(values) < 2:
            raise ValueError("the state register needs >= 2 values")
        self.values = values
        self.counter = 0
        self.pending0 = []          # FIFO: STATE0 values awaiting a pair

    def _next(self):
        v = self.values[self.counter % len(self.values)]
        self.counter += 1
        return v

    def draw0(self):
        v = self._next()
        self.pending0.append(v)
        return v

    def draw(self):
        if not self.pending0:
            return self._next()
        ref = self.pending0.pop(0)
        v = self._next()
        if v == ref:
            # only reachable with a 1-value register (guarded at init);
            # take one more step regardless -- deterministic either way
            v = self._next()
        return v


class TokenResolver:
    """Resolves one battery's step args: TITLE/BODY draws through the
    corpus iterators (real draws, real flips -- the caller's transaction),
    STATE/STATE0 through the cycler, VAMBRACE/captures from context.
    The counters track the per-iterator(+stratum) call counts (the
    dry-run stats); the memo makes each distinct token draw once per
    battery (the caller supplies a fresh memo per battery)."""

    def __init__(self, conn, seed, state_values, vambrace_key=None):
        self.conn = conn
        self.seed = seed
        self.vambrace_key = vambrace_key
        self.cycler = StateCycler(state_values)
        self.calls = {"title": {s: 0 for s in STRATA}, "body": 0}

    # -- the draws (the iterators execute legitimately; the content is
    #    the caller's to keep or discard)
    def _title(self, stratum, token):
        self.calls["title"][stratum] += 1
        res = draw_title(self.conn, self.seed, stratum)
        if res["status"] == "EXHAUSTED":
            raise CorpusExhausted("title", stratum, token)
        return res["content"]

    def _body(self, token):
        self.calls["body"] += 1
        res = draw_body(self.conn, self.seed)
        if res["status"] == "EXHAUSTED":
            raise CorpusExhausted("body", None, token)
        return res["content"]

    # -- the resolution
    def resolve(self, value, captures, memo):
        """Resolve one arg value (recursing through dicts/lists); a
        string wholly matching a token resolves via its kind; anything
        else passes through untouched."""
        if isinstance(value, dict):
            return {k: self.resolve(v, captures, memo)
                    for k, v in value.items()}
        if isinstance(value, list):
            return [self.resolve(v, captures, memo) for v in value]
        if not isinstance(value, str):
            return value
        m = RE_TITLE.match(value)
        if m:
            if value not in memo:
                memo[value] = self._title(m.group(1), value)
            return memo[value]
        if value == "{{VAMBRACE}}":
            if self.vambrace_key is None:
                raise KeyError("{{VAMBRACE}} resolved with no vambrace key"
                               " (the dry run supplies one)")
            return self.vambrace_key
        if value == "{{STATE0}}":
            return self.cycler.draw0()
        if value == "{{STATE}}":
            return self.cycler.draw()
        m = RE_TOKEN.match(value)
        if m:
            name = m.group(1)
            if name.startswith("BODY"):
                if value not in memo:
                    memo[value] = self._body(value)
                return memo[value]
            # a capture reference
            if name not in captures:
                raise KeyError("capture %r not yet resolved (the emission"
                               " order was violated or a setup step failed)"
                               % name)
            return captures[name]
        return value