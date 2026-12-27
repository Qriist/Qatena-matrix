"""Routing surface for the permutation definitions (the phase-3 inputs).

The per-verb definition files live in src/permutation_defs/ -- one committed
module per verb, the hand-authored semantic core (parameter dimensions,
value classes, validity filters, signature grammar, template pins, the
stratum seam). Generate.py goes through this module to reach them.

Status: the surface exists; the entry points land with the phase-3 build.
chain_put productionizes the prototype (scratch/matrix/prototype/); the
realization mechanics package (report 03, §11.1) is still in design
discussion.
"""