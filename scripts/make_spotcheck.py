"""Build data/spotcheck_sheet.md (15-paper stratified sample + every profiler/kernel/leakage 'Yes' paper)
and data/manual_overrides.csv template. Prints one line only."""
import csv, json, random
from pathlib import Path

D = Path(__file__).resolve().parent.parent / "data"
rows = list(csv.DictReader(open(D / "audit_table.csv", encoding="utf-8")))
ev = json.loads((D / "audit_evidence.json").read_text(encoding="utf-8"))
rng = random.Random(42)
cls = [r for r in rows if r["task"].startswith("HSI")]; seg = [r for r in rows if r["task"].startswith("RS")]
sample = rng.sample(cls, 8) + rng.sample(seg, 7)
ids = {r["id"] for r in sample}
flagged = [r for r in rows if r["id"] not in ids and
           (r["profiler"] != "NR" or r["kernel_note"] == "Y" or r["leakage_note"] == "Y")]

def block(r, why):
    e = ev.get(r["id"], {})
    q = lambda k: f'"{e[k]}"' if e.get(k) else "—"
    return "\n".join([
        f"### {r['id']} — {r['title'][:110]}",
        f"*{why}* · {r['task']} · {r['year']} · {r['venue'][:40]} · datasets: {r['datasets']}",
        "",
        "| field | value | evidence |", "|---|---|---|",
        f"| split | **{r['split']}** | disjoint: {q('split_disjoint')}<br>random: {q('split_random')} |",
        f"| leakage_note | {r['leakage_note']} | {q('leakage')} |",
        f"| multi_seed (runs / mean±std) | **{r['multi_seed']}** ({r['runs']} / {r['mean_std']}) | runs: {q('runs')}<br>±: {q('mean_std')} |",
        f"| params / flops / latency / vram | {r['params']} / {r['flops']} / {r['latency']} / {r['vram']} | flops: {q('flops')} |",
        f"| profiler | {r['profiler']} | {q('profiler')} |",
        f"| kernel_note | {r['kernel_note']} | {q('kernel_note')} |",
        f"| code | {r['code']} {r['code_url']} | {q('code')} |",
        f"| scan | {r['scan']} | |",
        "", "- [ ] verified   overrides: ", ""])

out = ["# Spot-check sheet (audit flags vs. full-text evidence)", "",
       f"Sample: 8 classification + 7 segmentation (seed 42) + {len(flagged)} extra papers flagged Yes for "
       "profiler / kernel_note / leakage. Record fixes in `manual_overrides.csv` "
       "(`paper_id` = the id after ###, `field` = audit_table column), then run `python scripts/apply_overrides.py`.", "",
       "Evidence `—` means the regex found nothing: confirm the field is truly not reported (NR/N) in the PDF.", ""]
out += ["## Stratified sample", ""] + [block(r, "sample") for r in sample]
if flagged: out += ["## Additional flagged papers", ""] + [block(r, "flagged") for r in flagged]
(D / "spotcheck_sheet.md").write_text("\n".join(out), encoding="utf-8")
ov = D / "manual_overrides.csv"
if not ov.exists():
    ov.write_text("paper_id,field,new_value,note\n", encoding="utf-8")
print(f"spotcheck_sheet.md: {len(sample)} sampled + {len(flagged)} flagged papers")
