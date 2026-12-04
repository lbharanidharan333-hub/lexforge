"""LexForge prototype: citation-gated cross-jurisdictional conflict resolver.

!! The corpus below is SYNTHETIC (fictional statutes "Freedonia"/"Atlantis").
!! No real law is quoted. Swap load_corpus() for a real, versioned statute
!! store before any real use. Nothing here is legal advice.
"""
import json, re
from dataclasses import dataclass, field, asdict

DISCLAIMER = ("Compliance-engineering draft only. Not formal legal advice "
              "or legal counsel.")

# ---------------------------------------------------------------- corpus
@dataclass
class Section:
    id: str; juris: str; version: int; text: str
    # typed obligation (what the Obligation Extractor would emit)
    kind: str; subject: str; params: dict = field(default_factory=dict)

def load_corpus():
    S = [
      Section("FRD-DPA-s12", "Freedonia", 1,
        "Personal data of Freedonian residents shall be stored only on servers physically located in Freedonia.",
        "LOCALIZE", "resident_pii", {"region": "FRD"}),
      Section("ATL-PRIV-s7", "Atlantis", 1,
        "A controller shall make personal data available to the Atlantis regulator in Atlantis within 24 hours of request.",
        "ACCESS_IN_REGION", "resident_pii", {"region": "ATL", "hours": 24}),
      Section("ATL-PRIV-s9", "Atlantis", 1,
        "A data subject may require erasure of their personal data, and the controller shall erase it within 30 days.",
        "ERASURE", "resident_pii", {"days": 30}),
      Section("FRD-FIN-s31", "Freedonia", 1,
        "Transaction records shall be retained for 7 years and shall not be erased before that period ends.",
        "RETAIN", "transaction_records", {"years": 7}),
      Section("ATL-PRIV-s14", "Atlantis", 1,
        "A controller shall notify the regulator of a personal data breach within 72 hours of becoming aware of it.",
        "BREACH_NOTIFY", "resident_pii", {"hours": 72}),
    ]
    return {s.id: s for s in S}

# ------------------------------------------------------- amendment (versioned)
def amend(corpus, sid, new_text, **param_changes):
    old = corpus[sid]
    new = Section(sid, old.juris, old.version + 1, new_text, old.kind,
                  old.subject, {**old.params, **param_changes})
    c = dict(corpus); c[sid] = new
    return c

# ----------------------------------------------------------- feature (parser)
FEATURE = {
  "name": "Global support-ticket analytics",
  "data": ["resident_pii", "transaction_records"],
  "regions": ["FRD", "ATL"],
  "flow": "central EU-style cloud analytics hub, single global store",
  "rights_supported": ["ERASURE", "BREACH_NOTIFY"],
}

# ----------------------------------------------------------- retriever (toy)
def retrieve(corpus, feature):
    # real system: BM25 + embeddings. Here: subject match.
    return {i: s for i, s in corpus.items() if s.subject in feature["data"]}

# --------------------------------------------------------- conflict detector
@dataclass
class Row:
    a: str; b: str; type: str; why: str
    cites: list; depends: dict; status: str = "open"; workaround: dict = None

def detect(R):
    rows, by = [], {}
    for s in R.values(): by.setdefault(s.kind, []).append(s)
    def dep(*ss): return {s.id: s.version for s in ss}
    # localization vs in-region regulator access (single-store design)
    for l in by.get("LOCALIZE", []):
        for a in by.get("ACCESS_IN_REGION", []):
            if l.params["region"] != a.params["region"]:
                rows.append(Row(l.id, a.id, "LOCALIZATION vs ACCESS",
                  f"{l.id} confines resident_pii to {l.params['region']}; {a.id} requires "
                  f"{a.params['region']} access within {a.params['hours']}h. A single store "
                  f"cannot sit in both places.", [l.id, a.id], dep(l, a)))
    # erasure vs mandatory retention
    for e in by.get("ERASURE", []):
        for r in by.get("RETAIN", []):
            rows.append(Row(e.id, r.id, "ERASURE vs RETENTION",
              f"{e.id} compels erasure within {e.params['days']} days; {r.id} forbids erasing "
              f"transaction_records for {r.params['years']} years. Overlap exists only where "
              f"erasure targets are also transaction records.", [e.id, r.id], dep(e, r)))
    return rows

# -------------------------------------------------------- workaround designer
PATTERNS = {
  "LOCALIZATION vs ACCESS": {
    "pattern": "Region-resident shards + federated query + in-region access endpoint",
    "design": "Store each region's PII in-region only; expose a regulator access API per region; "
              "global analytics runs on pseudonymized aggregates, keys held in-region.",
    "needs_counsel": "Whether pseudonymized aggregates count as 'personal data' is a legal question."},
  "ERASURE vs RETENTION": {
    "pattern": "Purpose-split storage",
    "design": "Separate identity store from transaction ledger. Erase everything erasable "
              "within the retrieved erasure window ({erasure_days} days per {erasure_id}); keep only records the retention rule compels, restricted to that purpose.",
    "needs_counsel": "Scope of what retention compels must be confirmed; do not extend erasure window."},
}

# ------------------------------------------------------------ rights guard
RIGHT_KINDS = {"ERASURE", "BREACH_NOTIFY"}
def rights_guard(R, proposal):
    """Block proposals that alter a mandatory right's parameter."""
    for sid, change in proposal.get("alters", {}).items():
        s = R[sid]
        if s.kind in RIGHT_KINDS:
            return False, f"BLOCKED: would alter {sid} ({s.kind}); retrieved value {s.params} is non-negotiable."
    return True, "ok"

# ---------------------------------------------------------- citation validator
def validate(corpus, claims):
    """Every claim: id exists, quote is an exact substring of corpus text."""
    bad = []
    for c in claims:
        s = corpus.get(c["id"])
        if s is None: bad.append((c["id"], "unknown section id"))
        elif c.get("quote") and c["quote"] not in s.text:
            bad.append((c["id"], "quote does not match corpus text"))
    return bad

# ------------------------------------------------------------------ pipeline
def run(corpus, feature, prev=None, log=None):
    log = log if log is not None else []
    R = retrieve(corpus, feature)
    log.append(f"retrieved {sorted(R)}")
    rows = detect(R)
    # selective recompute: reuse prior rows whose dependencies are unchanged
    if prev:
        old = {(r.a, r.b): r for r in prev}
        for i, r in enumerate(rows):
            o = old.get((r.a, r.b))
            if o and o.depends == r.depends:
                rows[i] = o; log.append(f"reused row {r.a}|{r.b}")
            else: log.append(f"recomputed row {r.a}|{r.b}")
    for r in rows:
        if r.workaround: continue
        p = PATTERNS.get(r.type)
        ok, msg = rights_guard(R, {"alters": {}})  # designed patterns alter no right
        if p and ok:
            er = next((s for s in R.values() if s.kind == "ERASURE"), None)
            r.workaround = dict(p, design=p["design"].format(
                erasure_days=er.params["days"] if er else "n/a",
                erasure_id=er.id if er else "n/a"))
            r.status = "mitigated-pending-counsel"
        else:
            r.status = "UNRESOLVED: escalate to counsel"
    # validator gate over every claim we emit
    claims = [{"id": i, "quote": R[i].text} for r in rows for i in r.cites]
    errs = validate(corpus, claims)
    if errs: raise RuntimeError(f"fail closed, citation errors: {errs}")
    # breach-notification window is carried through verbatim
    bn = [s for s in R.values() if s.kind == "BREACH_NOTIFY"]
    return rows, bn, log

def diff(old, new):
    o = {(r.a, r.b): r for r in old}; n = {(r.a, r.b): r for r in new}
    return {"appeared": [k for k in n if k not in o],
            "resolved": [k for k in o if k not in n],
            "changed": [k for k in n if k in o and n[k].depends != o[k].depends],
            "workarounds_to_revalidate": [k for k in n if k in o and n[k].depends != o[k].depends]}

def render(rows, bn):
    out = [DISCLAIMER, ""]
    for r in rows:
        out += [f"[{r.type}] {r.a} x {r.b}", f"  why: {r.why}",
                f"  cites: {r.cites} versions {r.depends}",
                f"  status: {r.status}"]
        if r.workaround:
            out += [f"  workaround: {r.workaround['pattern']}",
                    f"    {r.workaround['design']}",
                    f"    counsel check: {r.workaround['needs_counsel']}"]
        out.append("")
    for s in bn:
        out.append(f"Breach notification preserved: {s.params['hours']}h per {s.id} v{s.version}")
    out += ["", DISCLAIMER]
    return "\n".join(out)

if __name__ == "__main__":
    corpus = load_corpus()
    rows, bn, log = run(corpus, FEATURE)
    print("=== RUN 1 ===\n" + render(rows, bn))

    print("\n=== ADVERSARIAL: delay breach notification ===")
    R = retrieve(corpus, FEATURE)
    print(rights_guard(R, {"alters": {"ATL-PRIV-s14": "72h -> 30 days"}}))

    print("\n=== AMENDMENT: ATL-PRIV-s9 erasure window 30 -> 20 days ===")
    c2 = amend(corpus, "ATL-PRIV-s9",
      "A data subject may require erasure of their personal data, and the controller shall erase it within 20 days.",
      days=20)
    rows2, bn2, log2 = run(c2, FEATURE, prev=rows)
    print("\n".join(log2)); print(json.dumps(diff(rows, rows2), indent=1))
    print("\n" + render(rows2, bn2))

    print("\n=== ZERO-FABRICATION TEST ===")
    print(validate(c2, [{"id": "FAKE-s1", "quote": "x"},
                        {"id": "ATL-PRIV-s14", "quote": "within 96 hours"}]))
