"""Compact verification view for the 15-paper stratified sample: for each rubric field, the flag plus the
evidence for a Yes, or broad-search context windows for a No/NR (to catch false negatives)."""
import csv, json, random, re, sys
from pathlib import Path
import fitz

D = Path(__file__).resolve().parent.parent / "data"
rows = list(csv.DictReader(open(D / "audit_table_verified.csv", encoding="utf-8")))
ev = json.loads((D / "audit_evidence.json").read_text(encoding="utf-8"))
rng = random.Random(42)
cls = [r for r in rows if r["task"].startswith("HSI")]; seg = [r for r in rows if r["task"].startswith("RS")]
sample = rng.sample(cls, 8) + rng.sample(seg, 7)
I = re.I
BROAD = {"split": r"randomly|random(ly)? (select|chos|split|divid)|disjoint|non-overlap|official|standard (split|partition)|"
                  r"training and test(ing)? (set|sample)s?|for training|for testing",
         "leak": r"leak|overlap between|autocorrelation",
         "seed": r"\bseeds?\b|\bruns\b|repeat\w*|averag\w* (over|of)|±|standard deviation",
         "params": r"\bparam", "flops": r"FLOP|\bMACs?\b|computational (complexity|cost)",
         "lat": r"(?-i:FPS)|latency|inference (time|speed)|running time|test(ing)? time|training time|throughput",
         "vram": r"memory", "prof": r"thop|fvcore|ptflops|calflops|profil|torchinfo|mmengine|torchstat",
         "kern": r"selective.?scan|CUDA|Triton|kernel", "code": r"github|code (is|will be|are) (available|released)"}
FLAG = {"split": lambda r: r["split"], "leak": lambda r: r["leakage_note"], "seed": lambda r: f"{r['multi_seed']} runs={r['runs']}",
        "params": lambda r: r["params"], "flops": lambda r: r["flops"], "lat": lambda r: r["latency"], "vram": lambda r: r["vram"],
        "prof": lambda r: r["profiler"], "kern": lambda r: r["kernel_note"], "code": lambda r: r["code"] + " " + r["code_url"]}
EVK = {"split": ["split_disjoint", "split_random"], "leak": ["leakage"], "seed": ["runs", "mean_std"], "params": ["params"],
       "flops": ["flops"], "lat": ["latency"], "vram": ["vram"], "prof": ["profiler"], "kern": ["kernel_note"], "code": ["code"]}

def text(r):
    task = "cls" if r["task"].startswith("HSI") else "seg"
    stem = re.sub(r"[^\w]", "_", (r["arxiv"] or r["doi"] or r["title"]))[:60]
    t = " ".join(p.get_text() for p in fitz.open(D / "pdfs" / f"{task}_{stem}.pdf"))
    refs = [m.start() for m in re.finditer(r"\b(References|REFERENCES)\b", t)]
    if refs and refs[-1] > len(t) * 0.4: t = t[:refs[-1]]
    return re.sub(r"\s+", " ", t)

out = []
for i, r in enumerate(sample, 1):
    t = text(r); e = ev.get(r["id"], {})
    out.append(f"#{i} {r['id']} | {r['title'][:60]}")
    for f, rx in BROAD.items():
        flag = FLAG[f](r)
        ys = [e[k] for k in EVK[f] if e.get(k)]
        if ys:
            out.append(f"  {f}={flag} EV: " + " || ".join(y[:150] for y in ys))
        else:
            hits = [m for m in re.finditer(rx, t, I)]
            w = [t[max(0, m.start() - 70): m.end() + 70] for m in hits[:2]]
            out.append(f"  {f}={flag} hits={len(hits)}" + ("" if not w else " :: " + " || ".join(w)))
(D / "verify_view.txt").write_text("\n".join(out), encoding="utf-8")
print("ids:", [r["id"] for r in sample])
