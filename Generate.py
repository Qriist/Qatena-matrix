"""Generate.py -- the matrix repo's MAIN FILE (the one script it all runs
from): the orchestration entry.

The execution phases, in order -- each a DEDICATED source file (the
phases never share source files: blurring their functions makes the whole
less auditable):

  1) build the database .......... src/database.py (the schema home --
     the corpus tables + the matrix tables; the matrix-tables BUILDER
     also lives here -- the schema is one home, the phases compose
     through arguments)
  2) import the corpus ........... src/corpus_import.py (the walk +
     designation + dedupe logic -- the settled spec)
  3) fire the templated verb emitters ... THROUGH the routing surfaces:
     src/permutation_defs.py (the definition files -- the enumeration
     contract) -> src/database.py's builder (the matrix tables) ->
     src/emitters.py (the realization walk -- the per-verb emitter
     modules in src/emitters/)
  4) orchestrate the MCP calls (the mega database simulation) ...
     THROUGH the routing surface src/orchestrators.py (its own dedicated
     space; the runner + the halving loop live in src/orchestrators/).

THE DRY-RUN FLAG (`--dry-run`): the capacity-measurement walk -- phases
3+4 run IN MEMORY (no simulation vambrace, no MCP calls): phase 3's
battery emission is replaced by in-memory realization, phase 4's calls
by in-memory token resolution; the corpus iterators execute LEGITIMATELY
(real draws + real flips), the drawn content is discarded. EXHAUSTED is
the EXPECTED signal (the capacity measurement), surfaced as the
acquisition gauge at the end. The flag skips the emitters' walk and the
phase-4 run entirely.

Before the phases run, the main file clears the stale databases: check
for and DELETE `matrix.db` + `matrix_vambrace.db` +
`matrix_vambrace.history.db` in its own directory if they exist -- EVERY
run starts from a fresh database (the corpus import rebuilds from the
committed sources; the matrix tables rebuild from the definitions; the
simulation pair is phase 4's output, a NO-OP for now). The used flags are
NOT meant to persist between runs -- their job is within-run: they keep
the EMITTERS PROGRESSING PROGRAMMATICALLY (each consumption marks used;
the next draw advances to unused). The fresh DB per run is what makes
that work -- every run progresses from the full corpus -- and a stray
--seed run leaves no residue. The EMITTED flags likewise never persist in
the db: they are re-derived from the on-disk batteries every run (the
disk is the persistent anchor).

THE CAP: an artificial per-run limit on realized batteries (the user's
POC policy -- one-book corpus, phase 3 going + phase 4 POC'd). Default
1000; `--cap N` overrides. The ENUMERATION stays exhaustive (the
contract -- all 58,380 chain_put cases live in the db every run); only
the EMISSION is capped: the phase-3 realization walk realizes up to the
cap's cases per run and exits; the next run re-derives emitted from disk
and continues. (READING FLAGGED in report 04: per-run vs campaign-total
semantics -- under a campaign-total reading a re-run realizes nothing
new once the total is reached; a one-line budget change awaits the
user's word.)
"""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))

# THE SEED -- the launcher holds it (the top level, where it belongs),
# so it can actually seed based on an INPUT: the --seed argument
# overrides the default (the settled fixed constant, "for now for
# simplicity"). Consumers receive it FROM HERE -- modules never carry
# their own seed. WHO CONSUMES IT: the corpus import (the designation
# rolls) now; the MCP orchestration MIGHT when its phase lands; the
# database building and the template emitters do NOT.
SEED = 42

# THE CAP -- the artificial per-run limit on realized batteries (the
# user's POC policy). The --cap argument overrides; the emitters
# receive it FROM HERE like the seed.
CAP_DEFAULT = 1000

# the stale databases, deleted at the start of every run (the main
# file's own directory = the repo root): the matrix DB (fresh corpus
# import + fresh matrix tables each run) + the simulation pair (phase
# 4's output -- a NO-OP until that phase lands)
STALE_DB_FILES = ("matrix.db", "matrix_vambrace.db",
                  "matrix_vambrace.history.db")


def clear_stale_dbs():
    """Delete the stale DB files if they exist; report each removal."""
    for name in STALE_DB_FILES:
        path = os.path.join(ROOT, name)
        if os.path.exists(path):
            os.remove(path)
            print(f"[generate] removed stale {name}")
    # (no per-file 'missing' chatter: the absence is the normal state
    # until phase 4 lands)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # the seed input: --seed N overrides the launcher's default (the
    # settled fixed constant) -- the top-level placement exists so the
    # seed can come from an input
    seed = SEED
    if "--seed" in argv:
        seed = int(argv[argv.index("--seed") + 1])
    # the cap input: --cap N overrides the default (the per-run limit
    # on realized batteries)
    cap = CAP_DEFAULT
    if "--cap" in argv:
        cap = int(argv[argv.index("--cap") + 1])
    # the dry-run flag: the capacity-measurement walk (phases 3+4 in
    # memory; the iterators execute legitimately; the content discarded)
    dry_run = "--dry-run" in argv

    clear_stale_dbs()
    sys.path.insert(0, os.path.join(ROOT, "src"))
    import database
    import corpus_import

    print("[generate] phase 1: build the database")
    conn = database.build_database()

    print("[generate] phase 2: import the corpus (seed", seed, ")")
    corpus_import.run(conn, seed)
    # (the corpus import consumes the seed; the database building and
    # the template emitters do NOT; the MCP orchestration MIGHT -- it
    # receives the seed from here like the cap)

    print("[generate] phase 3: the matrix tables + the templated emitters"
          " (cap", cap, ")")
    import permutation_defs
    import emitters

    definitions = permutation_defs.load_all()
    database.build_matrix(conn, definitions)

    if dry_run:
        # the dry run REPLACES phase 3's emission + phase 4's calls with
        # the in-memory walk (the iterators execute legitimately; the
        # content discarded; EXHAUSTED is the expected signal)
        print("[generate] phase 3+4 (DRY RUN): the in-memory walk"
              " -- the capacity measurement")
        import orchestrators
        orchestrators.dry_run(conn, seed, definitions)
        conn.close()
        print("[generate] done (dry run)")
        return

    emitters.run(conn, definitions, cap)

    print("[generate] phase 4: the MCP orchestration (the simulation"
          " vambrace; cap", cap, ")")
    import orchestrators

    def _reset_corpus():
        """The halving loop's fresh-start callback: the corpus tables
        return to their imported state (the used flags are within-run;
        the designation rolls are seeded -- the re-import reproduces
        them exactly). The phases compose through ARGUMENTS: the runner
        receives this callback from the launcher, never imports phase 2.
        """
        conn.execute("DELETE FROM titles")
        conn.execute("DELETE FROM bodies")
        conn.commit()
        corpus_import.import_corpus(conn, seed)

    orchestrators.run_with_halving(conn, seed, definitions, cap,
                                   _reset_corpus)

    conn.close()
    print("[generate] done")


if __name__ == "__main__":
    main()