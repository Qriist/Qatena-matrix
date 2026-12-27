"""Routing surface for the phase-4 MCP orchestration.

The orchestrator modules live in src/orchestrators/ -- as-needed,
depending on how complex the orchestration side gets. The orchestrators
fire the MCP calls against the Qatena server (building the simulation
vambrace), consuming the emitted batteries and the corpus iterators
(src/corpus_iterator.py). Generate.py goes through this module to reach
them.

Status: the surface exists; the entry points land with the phase-4 POC.
The dry-run mechanism (the generator flag sizing the iterators against
the enumeration's draw estimates) rides this surface when built.
"""