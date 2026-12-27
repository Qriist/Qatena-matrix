"""Routing surface for the phase-3 templated verb emitters.

The emitter modules live in src/emitters/ -- as-needed, depending on how
complex the emission side gets. The emitters walk the matrix (cases with
emitted=0), realize the per-case JSONL batteries against the committed
templates, and keep the combinatorial walk on track via the emitted flag.
Generate.py goes through this module to reach them.

Status: the surface exists; the entry points land with the phase-3 build.
The realization mechanics package (report 03, §11.1: concrete value
selection, state-register cycling, capture resolution, precondition
ordering) is still in design discussion.
"""