"""Offline refs.bib cleanup: unique keys (a/b/c suffixes on collisions), HTML/Unicode superscripts -> LaTeX,
drop off-topic entries, write paper/refs.bib + data/bib_index.csv (key, doi/arxiv, year, title)."""
import csv, re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D, PAPER = ROOT / "data", ROOT / "paper"
PAPER.mkdir(exist_ok=True)
DROP_DOI = {"10.1109/acet67282.2025.11430365"}           # off-topic brain-tumour KD paper (not cited)
raw = (D / "refs.bib").read_text(encoding="utf-8")
entries = [e.strip() for e in re.split(r"\n(?=@)", raw) if e.strip().startswith("@")]

def field(e, f):
    m = re.search(rf"[,\s]{f}\s*=\s*", e, re.I)
    if not m: return ""
    i = m.end()
    if e[i] == "{":
        depth, j = 0, i
        while j < len(e):
            depth += {"{": 1, "}": -1}.get(e[j], 0)
            if depth == 0: break
            j += 1
        v = e[i + 1:j]
    else:
        v = re.match(r'"?([^",}]*)', e[i:]).group(1)
    return re.sub(r"\s+", " ", v).strip()

MONTHS = {"jan": "jan", "feb": "feb", "mar": "mar", "apr": "apr", "may": "may", "jun": "jun", "jul": "jul", "aug": "aug",
          "sep": "sep", "oct": "oct", "nov": "nov", "dec": "dec"}
PROTECT = ["MambaHSI", "3DSS-Mamba", "VMamba", "Mamba", "SSMs", "SSM", "HSI", "CLIP", "ISPRS", "PRISMA", "iSAID", "UAVid",
           "WHU-Hi", "OpenEarthMap", "LoveDA", "LiDAR", "SAR", "CNN", "UNet", "U-Net", "AVIRIS", "GRSS", "RS", "UAV", "3D", "2D",
           "IEEE", "GraphMamba", "SpectralMamba", "DualMamba", "WaveMamba", "MambaMoE", "Samba", "UNetMamba", "PPMamba",
           "MFMamba", "SwinMamba", "OSDMamba", "BRSMamba", "MMFNet", "CloudMamba", "CVMFusion", "ConvNeXtV2", "LMVMamba",
           "CAAMFormer", "VFM-MoME", "FEMNet", "HyMambaNet", "CM-UNet", "FAHM", "MRFP-Mamba", "SSUM", "AFA", "IGroupSS-Mamba",
           "MSFMamba", "HyperspectralMamba", "Mamba-in-Mamba", "H2", "Transformers", "Transformer"]
PROT_RX = re.compile(r"(?<![{\\\w-])(" + "|".join(re.escape(w) for w in sorted(PROTECT, key=len, reverse=True)) + r")(?![\w}])")

def normalise(e):
    # month: bare or braced full names -> 3-letter BibTeX macros
    e = re.sub(r"month\s*=\s*\{?([A-Za-z]+)\}?", lambda m: "month=" + MONTHS.get(m.group(1)[:3].lower(), m.group(1)), e)
    # doubled article IDs  pages={X--X} -> pages={X}
    e = re.sub(r"pages\s*=\s*\{(\w+)--\1\}", r"pages={\1}", e)
    # protect acronyms / model names in the title (outside existing braces and math)
    m = re.search(r"(?<![a-z])title\s*=\s*\{", e, re.I)
    if m:
        i = m.end(); depth, j = 1, i
        while j < len(e) and depth:
            depth += {"{": 1, "}": -1}.get(e[j], 0); j += 1
        t = e[i:j - 1]
        parts = re.split(r"(\$[^$]*\$|\{[^}]*\})", t)
        t = "".join(p if p.startswith(("$", "{")) else PROT_RX.sub(r"{\1}", p) for p in parts)
        t = re.sub(r"\{M\}\$\^3\$amba|M\$\^3\$amba", "{M$^3$amba}", t)
        e = e[:i] + t + e[j - 1:]
    return e

keep, seen_ids = [], set()
for e in entries:
    doi = field(e, "doi").lower(); ax = field(e, "eprint")
    pid = doi or ax
    if doi in DROP_DOI or (pid and pid in seen_ids): continue
    seen_ids.add(pid); keep.append(e)

keys = [re.match(r"@\w+\{([^,]+),", e).group(1) for e in keep]
cnt, idx = Counter(keys), defaultdict(int)
out, index = [], []
for e, k in zip(keep, keys):
    nk = k
    if cnt[k] > 1:
        nk = k + "abcdefgh"[idx[k]]; idx[k] += 1
    e = re.sub(r"^(@\w+\{)[^,]+,", lambda m: m.group(1) + nk + ",", e, count=1)
    e = re.sub(r"<sup>(\d+)</sup>", r"$^\1$", e)
    e = re.sub(r"</?(i|b|sub|scp|em)>", "", e)
    e = e.replace("³", "$^3$").replace("²", "$^2$").replace("‐", "-").replace("–", "--").replace("—", "---")
    e = re.sub(r"\s?\$\^(\d)\$\s?", r"$^\1$", e).replace("&amp;", "\\&")
    e = normalise(e)
    out.append(e)
    index.append([nk, field(e, "doi") or ("arXiv:" + field(e, "eprint") if field(e, "eprint") else ""),
                  field(e, "year"), field(e, "title")[:150]])
(PAPER / "refs.bib").write_text("\n\n".join(out) + "\n", encoding="utf-8")
with open(D / "bib_index.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["key", "id", "year", "title"]); w.writerows(index)
dups = [k for k, v in Counter(r[0] for r in index).items() if v > 1]
nonascii = sum(1 for e in out for ch in e if ord(ch) > 127)
print(f"entries={len(out)} renamed={sum(v for v in cnt.values() if v > 1)} dup_keys_left={len(dups)} non_ascii_chars={nonascii}")
