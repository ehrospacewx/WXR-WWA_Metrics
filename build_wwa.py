#!/usr/bin/env python3
"""Merge Bifrost WWA metrics exports into the shared file the verification page loads.

Upload raw exports (the JSON .txt or .json from Bifrost) to the repo, either at the top
level or in data/bifrost/. The GitHub Action runs this script, which:

  1. reads data/wwa/records.json (everything published so far),
  2. merges every export it finds, keeping the highest revision of each product,
  3. keeps only the fields the page scores (forecaster names, WMO text, map geometry
     and other unused fields are dropped),
  4. writes data/wwa/records.json and removes the processed exports.

Files at the top level that are not Bifrost exports are left alone.

Standard library only.   python scripts/build_wwa.py
"""
import json, sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path.cwd()  # the Action runs from the repo root; the script may sit in scripts/ or at the top
INBOX = ROOT / "data" / "bifrost"
OUT = ROOT / "data" / "wwa" / "records.json"

TOP = ["_id", "historyId", "revision", "iwwcId", "platformId", "stationName", "wwaType",
       "issueTime", "cancelDatetime", "status", "exercise", "training", "wwaText"]
CRIT = ["wwaType", "group", "text", "verifiable", "desiredLeadTime", "verificationDistance", "conditions"]
IC = ["verificationStatus", "threshold", "startTime", "endTime", "ufn", "verifications"]
VER = ["occurredTime", "observedTime", "phenom", "observedDistance", "explanation"]


def records_in(text):
    text = text.lstrip("﻿").strip()
    try:
        j = json.loads(text)
    except json.JSONDecodeError:
        return [json.loads(l) for l in text.splitlines() if l.strip()]
    if isinstance(j, list):
        return j
    for k in ("records", "data", "items", "results", "wwas"):
        if isinstance(j.get(k), list):
            return j[k]
    return [j] if isinstance(j, dict) and j.get("issuedCriteria") else []


def prune(r):
    out = {k: r[k] for k in TOP if k in r and r[k] not in (None, "")}
    if not out.get("wwaText") and r.get("message"):
        out["wwaText"] = r["message"]
    ics = []
    for ic in r.get("issuedCriteria") or []:
        c = {k: ic[k] for k in IC if k in ic}
        c["criteria"] = {k: (ic.get("criteria") or {})[k] for k in CRIT if k in (ic.get("criteria") or {})}
        if isinstance(c.get("verifications"), dict):
            c["verifications"] = {k: c["verifications"][k] for k in VER if k in c["verifications"]}
        ics.append(c)
    out["issuedCriteria"] = ics
    out["action"] = [{k: a[k] for k in ("actionType", "actionTime", "justification") if k in a}
                     for a in (r.get("action") or [])]
    return out


def rev(r):
    try:
        return int(r.get("revision") or 0)
    except (TypeError, ValueError):
        return 0


def main():
    recs = {}
    if OUT.exists():
        for r in json.loads(OUT.read_text()).get("records", []):
            recs[r.get("historyId") or r.get("_id")] = r
    before = len(recs)
    cand = [p for d in (INBOX, ROOT) for p in sorted(d.glob("*"))
            if p.is_file() and p.suffix.lower() in (".txt", ".json")]
    files, added, updated = [], 0, 0
    for p in cand:
        try:
            raw = records_in(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            raw = []
        if not any(isinstance(r, dict) and r.get("issuedCriteria") for r in raw):
            print(f"{p.relative_to(ROOT)}: not a Bifrost WWA export, left alone")
            continue
        files.append(p)
        n = 0
        for r in raw:
            if not isinstance(r, dict) or not r.get("issuedCriteria"):
                continue
            key = r.get("historyId") or r.get("_id")
            if not key:
                continue
            n += 1
            old = recs.get(key)
            if old is None:
                added += 1
            elif rev(r) < rev(old):
                continue
            elif rev(r) > rev(old):
                updated += 1
            recs[key] = prune(r)
        print(f"{p.name}: {n} products")
    rows = sorted(recs.values(), key=lambda r: (r.get("issueTime") or "", r.get("historyId") or ""))
    times = [r["issueTime"] for r in rows if r.get("issueTime")]
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": "Bifrost WWA metrics exports",
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(rows), "first": min(times, default=None), "last": max(times, default=None),
        "records": rows}, separators=(",", ":")))
    for p in files:
        p.unlink()
    print(f"{before} stored before, {added} new, {updated} updated, {len(rows)} now published")


if __name__ == "__main__":
    main()
