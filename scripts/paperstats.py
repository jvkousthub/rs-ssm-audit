"""Single source of truth for every number in the manuscript: audit_table_verified.csv + prisma_counts.json."""
import csv, json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D, PAPER = ROOT / "data", ROOT / "paper"
SCAN_ORDER = ["2D-bi/cross(SS2D)", "1D-spectral", "multi-dir/spiral", "3D-spectral-spatial", "1D-raster/vanilla-SSM", "non-causal", "NR"]
SCAN_LABEL = {"2D-bi/cross(SS2D)": "2D bi-/cross-scan (SS2D)", "1D-spectral": "1D spectral scan",
              "multi-dir/spiral": "Multi-directional / other", "3D-spectral-spatial": "3D spectral–spatial",
              "1D-raster/vanilla-SSM": "1D raster / token seq.", "non-causal": "Non-causal (no order)", "NR": "Not described"}

def rows():
    return list(csv.DictReader(open(D / "audit_table_verified.csv", encoding="utf-8")))

def prisma():
    return json.loads((D / "prisma_counts.json").read_text(encoding="utf-8"))

def group(task):
    r = rows()
    if task == "cls": return [x for x in r if x["task"].startswith("HSI")]
    if task == "seg": return [x for x in r if x["task"].startswith("RS")]
    return r

def scans(x):
    return [s for s in x["scan"].split("+") if s and s != "hybrid"]

def modality(x):
    m = x["modality"]
    if x["task"].startswith("HSI"):
        return "HSI + LiDAR/SAR" if "multisource" in m else "HSI only"
    if "multimodal" in m: return "Multimodal (optical + DSM)"
    if "SAR" in m: return "SAR"
    if "MSI" in m: return "Multispectral satellite"
    return "VHR optical (RGB/IRRG)"

METRICS = [  # key, label, predicate
    ("disj", "Disjoint/official split stated", lambda x: x["split"] in ("disjoint/official", "mixed")),
    ("leak", "Leakage discussed", lambda x: x["leakage_note"] == "Y"),
    ("seed", "Multi-seed / variance", lambda x: x["multi_seed"] == "Y"),
    ("params", "Params reported", lambda x: x["params"] == "Y"),
    ("flops", "FLOPs/MACs reported", lambda x: x["flops"] == "Y"),
    ("lat", "Measured latency/FPS", lambda x: x["latency"] == "Y"),
    ("vram", "Measured GPU memory", lambda x: x["vram"] == "Y"),
    ("prof", "FLOP profiler named", lambda x: x["profiler"] != "NR"),
    ("kern", "Scan-kernel FLOP note", lambda x: x["kernel_note"] == "Y"),
    ("code", "Code link in paper", lambda x: x["code"] == "Y"),
]

def compute():
    s = {}
    p = prisma(); ft = p["fulltext"]
    s.update({"id-total": p["identified_total"], "id-openalex": p["identified"]["openalex"], "id-arxiv": p["identified"]["arxiv"],
              "id-s2": p["identified"]["s2"], "dups": p["duplicates_removed"], "screened": p["screened"],
              "excl-ta": sum(p["excluded_title_abstract"].values()), "rsssm": p["included_rs_ssm"], "surveys": p["surveys"],
              "methods": p["methods"], "pool": p["audit_cls_seg"], "no-oa": p["audit_no_oa_fulltext"], "oa": p["audit_eligible_oa"],
              "ranked": ft["ranked_pool_per_task"]["cls"] + ft["ranked_pool_per_task"]["seg"],
              "ranked-cls": ft["ranked_pool_per_task"]["cls"], "ranked-seg": ft["ranked_pool_per_task"]["seg"],
              "sought": ft["reports_sought"], "notret": sum(ft["not_retrieved"].values()),
              "notret-403": ft["not_retrieved"].get("http_403", 0), "notret-202": ft["not_retrieved"].get("http_202", 0),
              "notret-html": ft["not_retrieved"].get("not_pdf(html/landing)", 0),
              "assessed": ft["assessed_for_eligibility"], "ft-excl": sum(ft["excluded"].values()),
              "ft-dups": sum(ft.get("duplicates_removed", {}).values()), "notneeded": ft["not_needed_after_target"],
              "n": ft["included"], "n-cls": ft["included_cls"], "n-seg": ft["included_seg"]})
    for k, v in p["methods_by_task"].items(): s[f"task-{k}"] = v
    sp = json.loads((D / "spotcheck_result.json").read_text(encoding="utf-8"))
    s.update({"spot-n": sp["papers"], "spot-cls": sp["papers_cls"], "spot-seg": sp["papers_seg"],
              "spot-fields": sp["fields_checked"], "spot-agree": sp["agree"],
              "spot-pct": f"{100 * sp['agree'] / sp['fields_checked']:.1f}",
              "spot-disagree": sp["fields_checked"] - sp["agree"], "fields-per-paper": len(METRICS)})
    ov = [o for o in csv.DictReader(open(D / "manual_overrides.csv", encoding="utf-8-sig")) if o["note"].startswith("Second check")]
    s.update({f"recheck-{k}": sum(o["field"] == f for o in ov) for k, f in (("seed", "multi_seed"), ("split", "split"), ("lat", "latency"), ("flops", "flops"), ("params", "params"), ("vram", "vram"))})
    lr = json.loads((D / "label_review.json").read_text(encoding="utf-8"))
    s.update({"lab-n": lr["papers"]})
    assert len(lr["checked_by_author"]) == lr["papers"], "paper text says every label was checked by an author"
    for g in ("all", "cls", "seg"):
        r = group(g); n = len(r)
        assert n > 0
        s[f"{g}-n"] = n
        for key, _, f in METRICS:
            c = sum(1 for x in r if f(x)); s[f"{g}-{key}"] = c; s[f"{g}-{key}-pct"] = round(100 * c / n)
        for lab, f in (("rand", lambda x: x["split"] == "random"), ("disjonly", lambda x: x["split"] == "disjoint/official"),
                       ("mixed", lambda x: x["split"] == "mixed"), ("splitnr", lambda x: x["split"] == "NR"),
                       ("runs", lambda x: x["runs"] != "NR"), ("hybrid", lambda x: "hybrid" in x["scan"])):
            c = sum(1 for x in r if f(x)); s[f"{g}-{lab}"] = c; s[f"{g}-{lab}-pct"] = round(100 * c / n)
        fl = [x for x in r if x["flops"] == "Y"]
        s[f"{g}-flops-noprof"] = sum(1 for x in fl if x["profiler"] == "NR")
        s[f"{g}-flops-nolat"] = sum(1 for x in fl if x["latency"] == "N")
        s[f"{g}-allfour"] = sum(1 for x in r if all(x[k] == "Y" for k in ("params", "flops", "latency", "vram")))
        sc = Counter(t for x in r for t in scans(x))
        for k in SCAN_ORDER: s[f"{g}-scan-{k}"] = sc.get(k, 0)
        mc = Counter(modality(x) for x in r)
        for lab, k in (("HSI only", "hsi"), ("HSI + LiDAR/SAR", "hsims"), ("VHR optical (RGB/IRRG)", "vhr"),
                       ("Multimodal (optical + DSM)", "dsm"), ("SAR", "sar"), ("Multispectral satellite", "msi")):
            s[f"{g}-mod-{k}"] = mc.get(lab, 0)
    ja = json.loads((D / "journal_reaudit.json").read_text(encoding="utf-8"))
    s.update({"preprint": ja["preprint_audited"], "preprint-pub": ja["preprint_with_journal_version"],
              "reaudit": len(ja["journal_oa_reaudited"]), "reaudit-fail": len(ja["journal_oa_not_retrieved"])})
    return s

def macro_key(k):
    return k.replace("/", "").replace("(", "").replace(")", "").replace("_", "")
