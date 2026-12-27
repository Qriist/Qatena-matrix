"""Generate.py -- the matrix repo's MAIN FILE (the one script it all runs
from): the orchestration entry.

The execution phases, in order -- each a DEDICATED source file (the
phases never share source files: blurring their functions makes the whole
less auditable):

  1) build the database .......... src/database.py (the schema home --
     the corpus tables now; the combinatorial matrix tables land here)
  2) import the corpus ........... src/corpus_import.py (the walk +
     designation + dedupe logic -- the settled spec)
  3) fire the templated verb emitters ... FUTURE (their own dedicated
     space -- TBD as we go)
  4) orchestrate the MCP calls (the mega database simulation) ... FUTURE

Before the phases run, the main file clears the stale databases: check
for and DELETE `matrix.db` + `matrix_vambrace.db` +
`matrix_vambrace.history.db` in its own directory if they exist -- EVERY
run starts from a fresh database (the corpus import rebuilds from the
committed sources; the simulation pair is phase 4's output, a NO-OP for
now). The used flags are NOT meant to persist between runs -- their job
is within-run: they keep the EMITTERS PROGRESSING PROGRAMMATICALLY (each
consumption marks used; the next draw advances to unused). The fresh DB
per run is what makes that work -- every run progresses from the full
corpus -- and a stray --seed run leaves no residue.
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

# the stale databases, deleted at the start of every run (the main
# file's own directory = the repo root): the matrix DB (fresh corpus
# import each run) + the simulation pair (phase 4's output -- a NO-OP
# until that phase lands)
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

    clear_stale_dbs()
    sys.path.insert(0, os.path.join(ROOT, "src"))
    import database
    import corpus_import

    print("[generate] phase 1: build the database")
    conn = database.build_database()

    print("[generate] phase 2: import the corpus (seed", seed, ")")
    corpus_import.run(conn, seed)
    # (phases 3-4 receive the seed the same way as their designs land --
    # and only if they consume it: the database building and the
    # template emitters do NOT, the MCP orchestration might)

    conn.close()
    # phases 3-4 append here as their dedicated files land -- the order
    # in this main file IS the execution order.
    print("[generate] done")


if __name__ == "__main__":
    main()