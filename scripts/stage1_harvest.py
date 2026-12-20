"""Stage 1: API harvest -> dedup -> title/abstract screening -> PRISMA counts -> OA audit list.

Sources: OpenAlex, arXiv, Semantic Scholar (bulk search). Writes everything to ../data;
prints only a compact summary (<30 lines) to stdout.
"""
import csv, json, re, sys, time, xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
import requests

OUT = Path(__file__).resolve().parent.parent / "data"
OUT.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "rs-ssm-review-harvester/0.1"}
YEARS = (2024, 2026)          # Mamba appeared Dec 2023; first RS adoptions 2024
AUDIT_TARGET = {"cls": 26, "seg": 26}

def log(*a):  # stderr only, keeps stdout compact
    print(*a, file=sys.stderr)

def get(url, params=None, tries=5):
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=60)
            if r.status_code == 200:
                return r
            if r.status_code in (429, 500, 502, 503):
                time.sleep(3 * (i + 1)); continue
            log("HTTP", r.status_code, url); return None
        except requests.RequestException as e:
            log("ERR", e); time.sleep(3 * (i + 1))
    return None

# ---------------- OpenAlex ----------------
OA_QUERIES = [
    "mamba remote sensing", "mamba hyperspectral", "mamba multispectral",
    "mamba semantic segmentation remote sensing", "mamba aerial image", "mamba satellite image",
    "state space model remote sensing", "state space model hyperspectral", "mamba SAR",
    "mamba change detection", "mamba pansharpening", "mamba land cover",
    "vision mamba earth observation", "mamba UAV image",
]

def inv2text(inv):
    if not inv: return ""
    pos = {}
    for w, idx in inv.items():
        for i in idx: pos[i] = w
    return " ".join(pos[i] for i in sorted(pos))

def harvest_openalex():
    recs = []
    sel = "id,doi,title,publication_year,publication_date,type,ids,open_access,best_oa_location,primary_location,cited_by_count,abstract_inverted_index"
    for q in OA_QUERIES:
        cursor = "*"
        while cursor:
            r = get("https://api.openalex.org/works", {
                "search": q, "filter": f"publication_year:{YEARS[0]}-{YEARS[1]}",
                "per_page": 200, "cursor": cursor, "select": sel})
            if not r: break
            j = r.json()
            for w in j.get("results", []):
                loc = w.get("primary_location") or {}
                src = (loc.get("source") or {}).get("display_name") or ""
                best = w.get("best_oa_location") or {}
                ids = w.get("ids") or {}
                recs.append({
                    "src": "openalex", "title": w.get("title") or "", "year": w.get("publication_year"),
                    "date": w.get("publication_date") or "", "doi": (w.get("doi") or "").replace("https://doi.org/", "").lower(),
                    "arxiv": "", "venue": src, "type": w.get("type") or "",
                    "abstract": inv2text(w.get("abstract_inverted_index")),
                    "cites": w.get("cited_by_count") or 0,
                    "oa_pdf": best.get("pdf_url") or "", "is_oa": (w.get("open_access") or {}).get("is_oa", False),
                    "openalex": w.get("id", ""),
                })
            cursor = j.get("meta", {}).get("next_cursor")
            if len(j.get("results", [])) < 200: break
            time.sleep(0.2)
    return recs

# ---------------- arXiv ----------------
ARXIV_Q = ('(abs:mamba OR abs:"state space model" OR abs:"state-space model") AND '
           '(abs:"remote sensing" OR abs:hyperspectral OR abs:multispectral OR abs:"aerial" OR '
           'abs:"satellite" OR abs:"earth observation" OR abs:SAR OR abs:"land cover")')
ATOM = "{http://www.w3.org/2005/Atom}"

def harvest_arxiv():
    recs, start = [], 0
    while True:
        r = get("http://export.arxiv.org/api/query", {
            "search_query": ARXIV_Q, "start": start, "max_results": 200,
            "sortBy": "submittedDate", "sortOrder": "descending"})
        if not r: break
        root = ET.fromstring(r.content)
        entries = root.findall(ATOM + "entry")
        if not entries: break
        for e in entries:
            aid = e.find(ATOM + "id").text.rsplit("/abs/", 1)[-1]
            aid = re.sub(r"v\d+$", "", aid)
            pub = e.find(ATOM + "published").text[:10]
            doi_el = e.find("{http://arxiv.org/schemas/atom}doi")
            recs.append({
                "src": "arxiv", "title": " ".join(e.find(ATOM + "title").text.split()),
                "year": int(pub[:4]), "date": pub, "doi": (doi_el.text.lower() if doi_el is not None else ""),
                "arxiv": aid, "venue": "arXiv", "type": "preprint",
                "abstract": " ".join(e.find(ATOM + "summary").text.split()), "cites": 0,
                "oa_pdf": f"https://arxiv.org/pdf/{aid}", "is_oa": True, "openalex": "",
            })
        start += 200
        if len(entries) < 200: break
        time.sleep(3.1)
    return [x for x in recs if YEARS[0] <= x["year"] <= YEARS[1]]

# ---------------- Semantic Scholar ----------------
S2_Q = '(mamba | "state space model") + ("remote sensing" | hyperspectral | multispectral | aerial | satellite | SAR)'

def harvest_s2():
    recs, token = [], None
    fields = "title,year,publicationDate,externalIds,venue,abstract,citationCount,openAccessPdf,publicationTypes"
    for _ in range(20):
        p = {"query": S2_Q, "fields": fields, "year": f"{YEARS[0]}-{YEARS[1]}"}
        if token: p["token"] = token
        r = get("https://api.semanticscholar.org/graph/v1/paper/search/bulk", p)
        if not r: break
        j = r.json()
        for w in j.get("data", []):
            ex = w.get("externalIds") or {}
            recs.append({
                "src": "s2", "title": w.get("title") or "", "year": w.get("year"),
                "date": w.get("publicationDate") or "", "doi": (ex.get("DOI") or "").lower(),
                "arxiv": ex.get("ArXiv") or "", "venue": w.get("venue") or "",
                "type": ",".join(w.get("publicationTypes") or []), "abstract": w.get("abstract") or "",
                "cites": w.get("citationCount") or 0,
                "oa_pdf": (w.get("openAccessPdf") or {}).get("url") or "",
                "is_oa": bool(w.get("openAccessPdf")), "openalex": "",
            })
        token = j.get("token")
        if not token: break
        time.sleep(1.5)
    return recs

# ---------------- dedup ----------------
def norm_title(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())[:120]

def merge(records):
    groups, key_of = [], {}
    for r in records:
        keys = [k for k in (("doi:" + r["doi"]) if r["doi"] else None,
                            ("arx:" + r["arxiv"]) if r["arxiv"] else None,
                            ("t:" + norm_title(r["title"])) if norm_title(r["title"]) else None) if k]
        gid = next((key_of[k] for k in keys if k in key_of), None)
        if gid is None:
            gid = len(groups); groups.append(dict(r, srcs={r["src"]}))
        else:
            g = groups[gid]; g["srcs"].add(r["src"])
            for f in ("doi", "arxiv", "abstract", "oa_pdf", "openalex", "date"):
                if not g.get(f) and r.get(f): g[f] = r[f]
            if r["src"] != "arxiv" and r["venue"] and g["venue"] in ("", "arXiv"): g["venue"] = r["venue"]
            g["cites"] = max(g["cites"], r["cites"]); g["is_oa"] = g["is_oa"] or r["is_oa"]
        for k in keys: key_of[k] = gid
    return groups

# ---------------- screening ----------------
RX_SSM = re.compile(r"\bmamba|\bstate[- ]space model|\bselective (scan|state)|\bS4\b|\bSSMs?\b", re.I)
RX_RS = re.compile(r"remote[- ]sens|hyperspectral|multispectral|\bHSI\b|\bSAR\b|synthetic aperture|aerial|satellite|"
                   r"earth observation|land[- ](cover|use)|sentinel|landsat|\bUAV\b|drone|pan[- ]?sharpen|\bLiDAR\b", re.I)
RX_RS_STRONG = re.compile(r"remote[- ]sens|hyperspectral|multispectral|satellite|aerial|\bUAV\b|\bSAR\b|synthetic aperture|"
    r"earth observation|land[- ]cover|geoscien|pan[- ]?sharpen|change detection|\bTGRS\b|\bGRSL\b|\bJSTARS\b|ISPRS|"
    r"Indian Pines|Pavia|Salinas|Potsdam|Vaihingen|LoveDA|\bHSI\b", re.I)
RX_RS_VENUE = re.compile(r"remote sens|geoscien|earth observ|photogramm|ISPRS|selected topics in applied earth|"
    r"earth science|geo-?spatial|geocarto|IGARSS|InGARSS", re.I)
RX_MED = re.compile(r"patholog|\bWSIs?\b|whole[- ]slide|histopath|\bMRI\b|\bCT\b|X-ray|retina|polyp|tumou?r|"
    r"\bcells?\b|clinical|medical|lesion|biomedical", re.I)
RX_SURVEY = re.compile(r"\b(survey|review|overview|tutorial)\b", re.I)
RX_NONENG = re.compile(r"(snake|black mamba|dendroaspis|venom)", re.I)
TASKS = [  # order = priority for the single primary label
    ("cd",   r"change detection|bi-?temporal"),
    ("pan",  r"pan[- ]?sharpen|image fusion|fusion of (hyperspectral|multispectral)"),
    ("sr",   r"super[- ]?resolution"),
    ("det",  r"object detection|ship detection|oriented (object|box)|detector"),
    ("seg",  r"semantic segmentation|segmentation|land[- ]cover mapping|building extraction|road extraction"),
    ("cls",  r"classification"),
    ("sar",  r"\bSAR\b|synthetic aperture"),
]
TASK_RX = [(k, re.compile(p, re.I)) for k, p in TASKS]

def task_of(text):
    hits = [k for k, rx in TASK_RX if rx.search(text)]
    if not hits: return "other", hits
    # cls/seg on SAR still count as cls/seg for audit; SAR label only when no dense/cls task
    for k in ("cd", "pan", "sr", "det", "seg", "cls", "sar"):
        if k in hits: return k, hits
    return "other", hits

def screen(rec):
    t = rec["title"] + " " + rec["abstract"]
    if not rec["title"]: return "no_title"
    if not (YEARS[0] <= (rec["year"] or 0) <= YEARS[1]): return "out_of_years"
    if RX_NONENG.search(t): return "off_topic"
    if not RX_SSM.search(t): return "no_ssm"
    venue_rs = bool(RX_RS_VENUE.search(rec.get("venue") or ""))
    if not (RX_RS_STRONG.search(t) or venue_rs): return "no_rs"
    # medical/biomedical unless clearly RS (RS term in title or RS venue)
    if RX_MED.search(t) and not (RX_RS_STRONG.search(rec["title"]) or venue_rs): return "medical"
    if re.search(r"erratum|correction to|retraction", rec["title"], re.I): return "erratum"
    if re.match(r"review for\b", rec["title"], re.I) or "publons" in (rec["venue"] or "").lower() \
            or "peer-review" in (rec["type"] or ""): return "peer_review_record"
    # SSM must be central: in title, or mentioned >=2 times in abstract (drops "compared with Mamba" papers)
    if not RX_SSM.search(rec["title"]) and len(RX_SSM.findall(rec["abstract"])) < 2: return "ssm_not_central"
    return "include"

def main():
    raw = OUT / "harvest_raw.jsonl"
    if raw.exists() and "--refresh" not in sys.argv:   # cache: avoid re-hitting APIs
        allr = [json.loads(l) for l in raw.read_text(encoding="utf-8").splitlines() if l.strip()]
    else:
        allr = []
        for name, fn in (("openalex", harvest_openalex), ("arxiv", harvest_arxiv), ("s2", harvest_s2)):
            recs = fn(); allr += recs; log(name, len(recs))
        raw.write_text("\n".join(json.dumps(r) for r in allr), encoding="utf-8")
    per_src = dict(Counter(r["src"] for r in allr))

    merged = merge(allr)
    excl = Counter(); included = []
    for g in merged:
        why = screen(g)
        if why != "include": excl[why] += 1; continue
        g["is_survey"] = bool(RX_SURVEY.search(g["title"]))
        g["task"], g["task_hits"] = task_of(g["title"] + " " + g["abstract"])
        included.append(g)

    surveys = [g for g in included if g["is_survey"]]
    methods = [g for g in included if not g["is_survey"]]

    # macro trend (all RS-SSM method papers) by half-year x task
    trend = Counter()
    for g in methods:
        d = g.get("date") or f"{g['year']}-01"
        half = f"{d[:4]}H{1 if int(d[5:7] or 1) <= 6 else 2}"
        trend[(half, g["task"])] += 1
    with open(OUT / "trend.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["period", "task", "n"])
        for (p, t), n in sorted(trend.items()): w.writerow([p, t, n])

    # eligibility for full-text audit: cls/seg, OA full text reachable
    def pdf_url(g):
        if g.get("arxiv"): return f"https://arxiv.org/pdf/{g['arxiv']}"
        return g.get("oa_pdf") or ""
    RX_PIX = re.compile(r"hyperspectral|multispectral|\bHSI\b|multi-?source|multimodal|LiDAR|\bMSI\b", re.I)
    RX_SCENE = re.compile(r"scene classification|scene recognition", re.I)
    def audit_ok(g):
        txt = g["title"] + " " + g["abstract"]
        if not RX_SSM.search(g["title"]): return False
        if not re.search(r"classif|segment", txt, re.I): return False
        if RX_MED.search(txt) and not RX_RS_STRONG.search(g["title"]): return False
        if g["task"] == "cls": return bool(RX_PIX.search(txt)) and not RX_SCENE.search(txt)
        return g["task"] == "seg" and not re.search(r"medical|lesion|tumou?r|MRI|\bCT\b", txt)
    cand = [g for g in methods if g["task"] in ("cls", "seg") and audit_ok(g)]
    no_oa = [g for g in cand if not pdf_url(g)]
    elig = [g for g in cand if pdf_url(g)]
    now = 2026.95
    for g in elig:
        g["cpy"] = g["cites"] / max(0.5, now - (g["year"] or 2025))
        g["pdf"] = pdf_url(g)
    selected = []
    for t, k in AUDIT_TARGET.items():
        pool = sorted([g for g in elig if g["task"] == t], key=lambda g: -g["cpy"])
        selected += pool[:k]
    sel_ids = {id(g) for g in selected}

    cols = ["sel", "task", "year", "date", "title", "venue", "doi", "arxiv", "cites", "cpy", "pdf", "srcs"]
    with open(OUT / "audit_candidates.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(cols)
        for g in sorted(elig, key=lambda g: (g["task"], -g["cpy"])):
            w.writerow([int(id(g) in sel_ids), g["task"], g["year"], g.get("date", ""), g["title"], g["venue"],
                        g["doi"], g["arxiv"], g["cites"], round(g["cpy"], 1), g["pdf"], "+".join(sorted(g["srcs"]))])
    with open(OUT / "screened_included.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["survey", "task", "year", "title", "venue", "doi", "arxiv", "cites", "srcs"])
        for g in included:
            w.writerow([int(g["is_survey"]), g["task"], g["year"], g["title"], g["venue"], g["doi"], g["arxiv"],
                        g["cites"], "+".join(sorted(g["srcs"]))])

    prisma = {
        "identified": per_src, "identified_total": len(allr),
        "duplicates_removed": len(allr) - len(merged), "screened": len(merged),
        "excluded_title_abstract": dict(excl), "included_rs_ssm": len(included),
        "surveys": len(surveys), "methods": len(methods),
        "methods_by_task": dict(Counter(g["task"] for g in methods)),
        "audit_cls_seg": len(cand), "audit_no_oa_fulltext": len(no_oa),
        "audit_eligible_oa": len(elig), "audit_selected": len(selected),
    }
    (OUT / "prisma_counts.json").write_text(json.dumps(prisma, indent=1), encoding="utf-8")

    # ---------- compact stdout ----------
    print(f"IDENTIFIED  openalex={per_src['openalex']} arxiv={per_src['arxiv']} s2={per_src['s2']} total={len(allr)}")
    print(f"DEDUP       removed={prisma['duplicates_removed']} unique_screened={len(merged)}")
    print("EXCLUDED    " + " ".join(f"{k}={v}" for k, v in excl.most_common()))
    print(f"INCLUDED    rs_ssm={len(included)} (surveys={len(surveys)}, methods={len(methods)})")
    print("BY_TASK     " + " ".join(f"{k}={v}" for k, v in Counter(g['task'] for g in methods).most_common()))
    print("BY_YEAR     " + " ".join(f"{k}={v}" for k, v in sorted(Counter(g['year'] for g in methods).items())))
    print(f"AUDIT       cls+seg={len(cand)} no_OA={len(no_oa)} OA_eligible={len(elig)} "
          f"(cls={sum(g['task']=='cls' for g in elig)}, seg={sum(g['task']=='seg' for g in elig)}) selected={len(selected)}")
    print(f"SELECTED    arxiv_pdf={sum(bool(g.get('arxiv')) for g in selected)} other_oa_pdf={sum(not g.get('arxiv') for g in selected)}")
    rs_surv = [g for g in surveys if RX_SSM.search(g["title"]) or
               (RX_RS_STRONG.search(g["title"]) and len(RX_SSM.findall(g["abstract"])) >= 2)]
    rs_surv.sort(key=lambda g: (not (RX_SSM.search(g["title"]) and RX_RS_STRONG.search(g["title"] + g["venue"])), -g["cites"]))
    ver = []
    for g in rs_surv[:8]:
        auth, venue, year = [], g["venue"], g["year"]
        if g["doi"]:
            r = get("https://api.crossref.org/works/" + g["doi"])
            if r:
                m = r.json()["message"]
                auth = [f"{a.get('family','')}, {a.get('given','')}".strip(", ") for a in m.get("author", [])]
                venue = (m.get("container-title") or [venue])[0]
                year = (m.get("issued", {}).get("date-parts") or [[year]])[0][0]
        elif g["arxiv"]:
            r = get("http://export.arxiv.org/api/query", {"id_list": g["arxiv"]})
            if r:
                e = ET.fromstring(r.content).find(ATOM + "entry")
                auth = [a.find(ATOM + "name").text for a in e.findall(ATOM + "author")]
        ver.append({"authors": auth, "title": g["title"], "year": year, "venue": venue,
                    "doi": g["doi"], "arxiv": g["arxiv"], "cites": g["cites"], "verified_by": "crossref" if g["doi"] else "arxiv"})
    (OUT / "anchor_surveys.json").write_text(json.dumps(ver, indent=1, ensure_ascii=False), encoding="utf-8")
    print("SURVEYS (verified, top8):")
    for v in ver:
        a = v["authors"]; au = (a[0] + (" et al." if len(a) > 1 else "")) if a else "NR"
        print(f"  {au[:26]} | {v['title'][:52]} | {v['year']} | {v['venue'][:22]} | {v['doi'] or 'arXiv:'+v['arxiv']}")

if __name__ == "__main__":
    main()
