"""Write data/spotcheck_extracts.txt: for each paper in spotcheck_sheet.md, header metadata + the most
protocol-relevant text blocks (experiments/datasets/implementation/complexity), capped ~6000 chars, in
document order. Prints one line only."""
import csv, re
from pathlib import Path
import fitz

D = Path(__file__).resolve().parent.parent / "data"
CAP = 6000
KEY = re.compile(r"split|dataset|train|test|validation|seed|\bruns?\b|repeat|FLOP|MACs|param|latency|FPS|inference time|"
                 r"memory|thop|fvcore|ptflops|calflops|code|github|random|disjoint|official|±|standard deviation|"
                 r"implementation detail|epoch|batch size|GPU", re.I)
SEC = re.compile(r"experiment|dataset|implementation|complexity|efficien|setting", re.I)

ids = re.findall(r"^### (\S+) — ", (D / "spotcheck_sheet.md").read_text(encoding="utf-8"), re.M)
rows = {r["id"]: r for r in csv.DictReader(open(D / "audit_table.csv", encoding="utf-8"))}
out, missing = [], []
for pid in ids:
    r = rows[pid]; task = "cls" if r["task"].startswith("HSI") else "seg"
    stem = re.sub(r"[^\w]", "_", (r["arxiv"] or r["doi"] or r["title"]))[:60]
    path = D / "pdfs" / f"{task}_{stem}.pdf"
    if not path.exists(): missing.append(pid); continue
    doc = fitz.open(path)
    blocks = []
    for pg in doc:
        for b in pg.get_text("blocks"):
            txt = re.sub(r"\s+", " ", b[4]).strip()
            if len(txt) > 40: blocks.append(txt)
    # drop references section
    ref = max((i for i, b in enumerate(blocks) if re.fullmatch(r"(\d+\.?\s*)?(References|REFERENCES|Bibliography)", b[:20].strip())),
              default=None)
    if ref and ref > len(blocks) * 0.4: blocks = blocks[:ref]
    in_sec = [False] * len(blocks); cur = False
    for i, b in enumerate(blocks):
        if len(b) < 90 and SEC.search(b): cur = True
        in_sec[i] = cur
    scored = sorted(range(len(blocks)), key=lambda i: -(len(KEY.findall(blocks[i])) + (3 if in_sec[i] else 0)))
    keep, n = set(), 0
    for i in scored:
        if len(KEY.findall(blocks[i])) == 0: break
        if n + len(blocks[i]) > CAP: continue
        keep.add(i); n += len(blocks[i])
    out.append("=" * 100)
    out.append(f"ID: {pid} | {r['task']} | {r['year']} | {r['venue']}\nTITLE: {r['title']}\n"
               f"FLAGS: split={r['split']} leak={r['leakage_note']} multi_seed={r['multi_seed']} runs={r['runs']} "
               f"params={r['params']} flops={r['flops']} latency={r['latency']} vram={r['vram']} profiler={r['profiler']} "
               f"kernel_note={r['kernel_note']} code={r['code_url'] or 'N'} scan={r['scan']}")
    out.append("-" * 100)
    out += [f"[p{i}] {blocks[i]}" for i in sorted(keep)]
(D / "spotcheck_extracts.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
print(f"spotcheck_extracts.txt: {len(ids) - len(missing)} papers written, missing PDFs: {missing}")
