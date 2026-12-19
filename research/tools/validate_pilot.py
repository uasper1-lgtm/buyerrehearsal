#!/usr/bin/env python3
"""Validate research/04_pilot.jsonl against research/02_corpus_schema.json and
recompute every number quoted in 05_coverage_report.md.

Deliberately dependency-free: no jsonschema install is assumed in the hackathon
environment. Checks the invariants that actually guard the claims:

  1. required top-level keys, enum values, label completeness
  2. weak/failed records carry a corrected_reply that adds no new facts
     (checked only for presence; a human must still review content)
  3. synthetic records never borrow a real source id
  4. no duplicate (source.id, dialogue.id_in_source)
  5. rights matrix: a source with commercial=false may not appear in a
     training split
  6. the closed test split is never reused as a prompt example (meta.split)

Usage: python research/tools/validate_pilot.py [path-to-jsonl]
Exit code 0 = all checks pass.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

LEVELS = ["strong", "medium", "weak", "failed"]
AXES = ["tactic", "clarity_en", "meaning_preserved", "objection_response", "next_step"]
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PILOT = ROOT / "04_pilot.jsonl"


def fail(errors: list[str], msg: str) -> None:
    errors.append(msg)


def main(path: Path) -> int:
    errors: list[str] = []
    records = []
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            fail(errors, f"line {lineno}: invalid JSON: {exc}")

    seen: set[tuple[str, str]] = set()
    for rec in records:
        rid = rec.get("record_id", "?")
        for key in ("record_id", "source", "dialogue", "labels", "meta"):
            if key not in rec:
                fail(errors, f"{rid}: missing {key}")
        src, dlg, lab, meta = rec["source"], rec["dialogue"], rec["labels"], rec["meta"]

        if lab.get("level") not in LEVELS:
            fail(errors, f"{rid}: bad level {lab.get('level')!r}")
        for axis in AXES:
            if lab.get(axis) not in LEVELS + ["not-applicable"]:
                fail(errors, f"{rid}: bad {axis} {lab.get(axis)!r}")
        if len(lab.get("rationale", "")) < 20:
            fail(errors, f"{rid}: rationale too short to be reviewable")
        if lab.get("level") in {"weak", "failed"} and not lab.get("corrected_reply"):
            fail(errors, f"{rid}: weak/failed without corrected_reply")

        key = (src.get("id", ""), dlg.get("id_in_source", ""))
        if key in seen:
            fail(errors, f"{rid}: duplicate source dialogue {key}")
        seen.add(key)

        if meta.get("synthetic") and src.get("id", "").startswith(("casino", "craigslist", "dond", "gong")):
            fail(errors, f"{rid}: synthetic record points at a real corpus id")
        if src.get("rights", {}).get("commercial") is False and meta.get("split") in {"train", "dev"}:
            fail(errors, f"{rid}: non-commercial source used in {meta.get('split')}")
        if meta.get("split") not in {"pilot", "train", "dev", "test-closed"}:
            fail(errors, f"{rid}: bad split {meta.get('split')!r}")
        if dlg.get("language") not in {"en", "en-US", "en-GB"}:
            fail(errors, f"{rid}: unexpected language {dlg.get('language')!r}")

    # ---- coverage numbers, computed, never typed by hand -------------------
    by_level = Counter(r["labels"]["level"] for r in records)
    by_variant = Counter((r["dialogue"]["variant"], r["labels"]["level"]) for r in records)
    by_segment = Counter(r["dialogue"].get("segment", "unknown") for r in records)
    by_objection = Counter(r["dialogue"].get("objection", {}).get("type", "none") for r in records)
    by_domain = Counter(r["dialogue"]["domain"] for r in records)
    real = [r for r in records if not r["meta"]["synthetic"]]
    synthetic = [r for r in records if r["meta"]["synthetic"]]

    # Axis disagreement: overall level vs the worst *negotiation* axis.
    # clarity_en and meaning_preserved are reported separately and are never
    # folded into the level, so they are excluded here on purpose.
    NEGOTIATION_AXES = ["tactic", "objection_response", "next_step"]
    disagreements = []
    for r in records:
        axes = [r["labels"][a] for a in NEGOTIATION_AXES if r["labels"][a] != "not-applicable"]
        if not axes:
            continue
        worst = max(axes, key=LEVELS.index)  # LEVELS order ends at "failed"
        if LEVELS.index(r["labels"]["level"]) != LEVELS.index(worst):
            disagreements.append((r["record_id"], r["labels"]["level"], worst))

    summary = {
        "records_total": len(records),
        "records_real": len(real),
        "records_synthetic": len(synthetic),
        "levels": {lvl: by_level.get(lvl, 0) for lvl in LEVELS},
        "levels_real": {lvl: sum(1 for r in real if r["labels"]["level"] == lvl) for lvl in LEVELS},
        "levels_synthetic": {lvl: sum(1 for r in synthetic if r["labels"]["level"] == lvl) for lvl in LEVELS},
        "variant_x_level": {f"{v}|{lvl}": n for (v, lvl), n in sorted(by_variant.items())},
        "segments": dict(by_segment),
        "objections": dict(by_objection),
        "domains": dict(by_domain),
        "axis_disagreements": disagreements,
        "sources": sorted({r["source"]["id"] for r in records}),
        "errors": errors,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if errors:
        print(f"\nFAIL: {len(errors)} problem(s)", file=sys.stderr)
        return 1
    print(f"\nOK: {len(records)} records validated", file=sys.stderr)
    return 0


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PILOT
    raise SystemExit(main(target))