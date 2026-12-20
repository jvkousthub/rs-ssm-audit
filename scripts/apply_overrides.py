"""Merge data/manual_overrides.csv into data/audit_table.csv (writes audit_table_verified.csv; original kept).
Prints count of applied overrides and any unknown ids/fields."""
import csv
from pathlib import Path

D = Path(__file__).resolve().parent.parent / "data"
rows = list(csv.DictReader(open(D / "audit_table.csv", encoding="utf-8")))
by_id = {r["id"]: r for r in rows}
cols = list(rows[0].keys()) + ["manual_override"]
for r in rows: r["manual_override"] = ""
applied, bad = 0, []
for o in csv.DictReader(open(D / "manual_overrides.csv", encoding="utf-8")):
    r = by_id.get(o["paper_id"].strip())
    f = o["field"].strip()
    if r is None or f not in r: bad.append(f"{o['paper_id']}:{f}"); continue
    r[f] = o["new_value"].strip(); r["manual_override"] += f"{f};"; applied += 1
with open(D / "audit_table_verified.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, cols); w.writeheader(); w.writerows(rows)
print(f"applied={applied} rejected={len(bad)} {bad[:5]}")
