"""src/emitters/chain_put.py -- PHASE 3: the chain_put battery emitter.

THE SEMANTICS side: realize(defmod, sig, case_id) -> [step, ...] turns one
case signature into the battery's step lines (the mechanics -- the walk,
the battery writing, the flag updates -- ride the src/emitters.py routing
surface). The container shape per iteration-02 report 02: setup steps
realize the case's precondition tag (the emission-order principle holds
structurally: a reference never precedes its referent's setup step), the
TARGET call is LAST, and args values are TOKENS -- never content (the
closed token vocabulary is DEFERRED per the settled constraint; the token
symbols below are the emitter's illustrative convention, recorded here so
the phase-4 runner can resolve them):

  {{VAMBRACE}}            the simulation vambrace key (phase 4 resolves).
  {{TITLE:C}}             the host chain's name (setup draw; by-alias /
                          by-id-same targets reuse it).
  {{TITLE:C_NEW}}         the rename target's new untaken name.
  {{TITLE:I<j>}} / {{TITLE:R<k>}}
                          intention / ruling entity names; j / k = the
                          1-based array positions (array items denote
                          DISTINCT entities -- each gets its own draw).
  {{TITLE:I_AUX}}         the auxiliary ruling parent (an edge=fresh
                          existing entry must NOT parent under the host;
                          with no existing intention to parent under, an
                          aux intention is created -- stratum I per the
                          capacity estimate's assumption, wrinkle W7).
  {{STATE}} / {{BODY<k>}}      target-side ruling content draws.
  {{STATE0}} / {{BODY0}}       the setup-side KNOWN current values (the
                          ruling-content-known precondition; the chg pair
                          must resolve to values DIFFERENT from these --
                          the runner's concern).
  {{CHAIN_ID:1}} / {{INTENTION_ID:<j>}} / {{INTENTION_ID:AUX}}
                          capture references (setup steps declare
                          captures; later steps reference).

SETUP ORDER (the fixed dependency order the precondition tags derive
into): chain-exists -> intention-exists (+ intention-flag-known rides the
creation call) -> membership-preexists (attach) -> [aux intention] ->
ruling-exists (+ ruling-content-known rides the creation; ruling-
edge-preexists = the host parentage) -> TARGET last.

EMITTER CHOICES on the confirmed collapses (adjudication #2 -- recorded,
not re-litigated):
  - new:na=0 supplies no_autolink: 0 EXPLICITLY (the omitted variant is
    the collapse's other face -- recording-equivalent, an emitter choice).
  - ex:na=sil OMITS no_autolink (the supply-the-current variant is the
    other face). ex:na=flip: setup creates flag 0, the target supplies 1.
  - content=chg's which-field face (collapsed to one class) is cycled
    3-way by case_id (0: state-only / 1: body-only / 2: both) so the
    collapse's hidden dimension keeps coverage across the emission (the
    report-03 f=2/3 landing). The state-register VALUE cycling is a
    phase-4 (runner) concern -- the register is discovered at run time,
    never hard-coded here.
"""

VB = "{{VAMBRACE}}"


def realize(defmod, sig, case_id):
    addr, i_tokens, r_tokens = defmod.parse_signature(sig)
    i_dims = [dict(defmod.token_dims(t, defmod.INTENTION_CLASSES))
              for t in i_tokens]
    r_dims = [dict(defmod.token_dims(t, defmod.RULING_CLASSES))
              for t in r_tokens]

    steps = []

    def add(tool, args, captures=None, note=""):
        step = {"step": len(steps) + 1, "tool": tool}
        if args is not None:
            step["args"] = args
        if captures:
            step["captures"] = captures
        if note:
            step["note"] = note
        steps.append(step)

    have_host = addr != "fresh"
    existing_i = [j for j, d in enumerate(i_dims, 1)
                  if d["name"] == "existing"]
    ex_r = [(k, d) for k, d in enumerate(r_dims, 1)
            if d["name"] == "existing"]
    edge_f = any(d["edge"] == "fresh" for _, d in ex_r)

    # 1. chain-exists (the host)
    if have_host:
        add("chain_put", {"vambrace": VB, "name": "{{TITLE:C}}"},
            {"CHAIN_ID:1": "chain_id"},
            "setup: chain-exists (the host chain)")

    # 2. intention-exists (+ flag-known rides the creation; membership-
    #    preexists rides an attach step). The first existing intention is
    #    captured when an edge=fresh ruling needs it as a parent.
    for j in existing_i:
        d = i_dims[j - 1]
        note = "setup: intention-exists"
        if d["na"] == "flip":
            note += " + intention-flag-known (flag 0; the target supplies" \
                    " 1 -> flip)"
        captures = None
        if edge_f and j == existing_i[0]:
            captures = {"INTENTION_ID:%d" % j: "intention_id"}
        add("intention",
            {"vambrace": VB, "action": "put",
             "name": "{{TITLE:I%d}}" % j, "no_autolink": 0},
            captures, note)
        if d["map"] == "pre":
            add("intention",
                {"vambrace": VB, "action": "attach",
                 "name": "{{TITLE:I%d}}" % j, "chain": "{{CHAIN_ID:1}}"},
                None, "setup: membership-preexists")

    # 3. the auxiliary ruling parent (edge=fresh entries must not parent
    #    under the host; an existing intention serves when available)
    parent_ref = None
    if edge_f:
        if existing_i:
            parent_ref = "{{INTENTION_ID:%d}}" % existing_i[0]
        else:
            add("intention",
                {"vambrace": VB, "action": "put",
                 "name": "{{TITLE:I_AUX}}"},
                {"INTENTION_ID:AUX": "intention_id"},
                "setup: auxiliary ruling parent (stratum I; the host edge"
                " must stay fresh)")
            parent_ref = "{{INTENTION_ID:AUX}}"

    # 4. ruling-exists (+ content-known rides the creation; the edge face
    #    picks the parent: pre = the host, fresh = the aux parent)
    for k, d in ex_r:
        if d["edge"] == "pre":
            parents = ["{{CHAIN_ID:1}}"]
            note = ("setup: ruling-exists + ruling-edge-preexists (the"
                    " ruling parents under the host chain)")
        else:
            parents = [parent_ref]
            note = ("setup: ruling-exists (the ruling parents under the aux"
                    " parent -- the host edge must stay fresh)")
        args = {"vambrace": VB, "action": "put",
                "name": "{{TITLE:R%d}}" % k, "parents": parents}
        if d["content"] == "changed":
            args["state"] = "{{STATE0}}"
            args["body"] = "{{BODY0}}"
            note += (" + ruling-content-known (the target supplies a"
                     " change)")
        add("ruling", args, None, note)

    # 5. TARGET (last): the call whose shape the signature keys
    if addr == "fresh":
        args = {"vambrace": VB, "name": "{{TITLE:C}}"}
    elif addr == "by-alias":
        args = {"vambrace": VB, "name": "{{TITLE:C}}"}
    elif addr == "by-id":
        args = {"vambrace": VB, "chain_id": "{{CHAIN_ID:1}}"}
    elif addr == "by-id-same":
        args = {"vambrace": VB, "chain_id": "{{CHAIN_ID:1}}",
                "name": "{{TITLE:C}}"}
    elif addr == "rename":
        args = {"vambrace": VB, "chain_id": "{{CHAIN_ID:1}}",
                "name": "{{TITLE:C_NEW}}"}
    else:
        raise ValueError("unknown addressing class: %r" % addr)

    if i_tokens:
        arr = []
        for j, d in enumerate(i_dims, 1):
            item = {"name": "{{TITLE:I%d}}" % j}
            na = d["na"]
            if na == "0":
                item["no_autolink"] = 0
            elif na in ("1", "flip"):
                # new: explicit 1; flip: the target supplies 1 (the setup
                # created flag 0 -- the flip)
                item["no_autolink"] = 1
            # silent: omitted (the collapse's emitter choice)
            arr.append(item)
        args["intentions"] = arr
    if r_tokens:
        arr = []
        for k, d in enumerate(r_dims, 1):
            item = {"name": "{{TITLE:R%d}}" % k}
            if d["name"] == "new":
                if d["state"] == "explicit":
                    item["state"] = "{{STATE}}"
                if d["body"] == "string":
                    item["body"] = "{{BODY%d}}" % k
            elif d["content"] == "changed":
                # the which-field face cycle (case_id-deterministic)
                face = case_id % 3
                if face in (0, 2):
                    item["state"] = "{{STATE}}"
                if face in (1, 2):
                    item["body"] = "{{BODY%d}}" % k
            arr.append(item)
        args["rulings"] = arr

    note = "TARGET: %s" % addr
    if i_tokens:
        note += "; %d intention item(s)" % len(i_tokens)
    if r_tokens:
        note += "; %d ruling entry(ies)" % len(r_tokens)
    add("chain_put", args, None, note)
    return steps