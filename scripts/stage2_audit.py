"""Stage 2: buffered OA PDF download -> full-text eligibility -> protocol/efficiency audit -> refs.bib.

Reads data/audit_candidates.csv (Stage 1). Never prints PDF text; stdout is a compact summary only.
Outputs: data/pdfs/, audit_table.csv, audit_evidence.json, fulltext_log.csv, refs.bib, prisma_counts.json (updated).
"""
import csv, json, re, sys, time, xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
import requests, fitz

D = Path(__file__).resolve().parent.parent / "data"
PDF = D / "pdfs"; PDF.mkdir(exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0 (academic literature audit; non-commercial)"}
OFFLINE = "--offline" in sys.argv     # cached PDFs only; no network (also skips refs.bib rebuild)
POOL, TARGET = {"cls": 45, "seg": 70}, 25   # seg pool widened: 45 yielded <24 valid (logged in PRISMA)          # ranked pool per task; stop at 25 valid (24-26 band)
ATOM = "{http://www.w3.org/2005/Atom}"

def log(*a): print(*a, file=sys.stderr)

def get(url, tries=3, **kw):
    for i in range(tries):
        try:
            r = requests.get(url, headers=kw.pop("headers", UA), timeout=60, **kw)
            if r.status_code == 200: return r
            if r.status_code in (429, 503): time.sleep(5 * (i + 1)); continue
            return r
        except requests.RequestException as e:
            log("ERR", url, e); time.sleep(3)
    return None

# ---------------- regexes ----------------
I = re.I
RX_SSM = re.compile(r"\bmamba|state[- ]space model|selective scan|\bSSMs?\b|\bSS2D\b", I)
RX_RS = re.compile(r"remote[- ]sens|hyperspectral|multispectral|satellite|aerial|\bUAV\b|\bSAR\b|earth observation|"
                   r"land[- ]cover|Indian Pines|Pavia|Salinas|Potsdam|Vaihingen|LoveDA|\bHSI\b", I)
RX_MED = re.compile(r"patholog|whole[- ]slide|histopath|\bMRI\b|polyp|tumou?r|clinical|medical|lesion", I)
DATASETS = {
    "IndianPines": r"Indian[- ]?Pines", "PaviaU": r"Pavia[- ]?Univ|\bPaviaU\b|\bPU dataset", "PaviaC": r"Pavia[- ]?C(entre|enter)",
    "Salinas": r"Salinas", "Houston2013": r"Houston[- ]?2013|Houston 13|Houston dataset", "Houston2018": r"Houston[- ]?2018",
    "KSC": r"Kennedy Space|\bKSC\b", "Botswana": r"Botswana", "WHU-Hi": r"WHU-?Hi|LongKou|HanChuan|HongHu",
    "Trento": r"\bTrento\b", "MUUFL": r"MUUFL", "Augsburg": r"Augsburg", "Berlin": r"\bBerlin\b", "Xuzhou": r"Xuzhou",
    "QUH": r"QUH|Qingyun|Tangdaowan", "Potsdam": r"Potsdam", "Vaihingen": r"Vaihingen", "LoveDA": r"LoveDA",
    "iSAID": r"iSAID", "UAVid": r"UAVid", "OpenEarthMap": r"OpenEarthMap", "DeepGlobe": r"DeepGlobe", "GID": r"\bGID\b|Gaofen Image",
    "WHU-Building": r"WHU[- ]?(aerial|building)", "Massachusetts": r"Massachusetts", "Inria": r"Inria",
    "FLAIR": r"\bFLAIR\b", "FBP": r"Five[- ]Billion", "LoveDA": r"LoveDA", "UDD": r"\bUDD\d?\b", "Chesapeake": r"Chesapeake",
    "WHU-Cloud/38-Cloud/etc": r"38-Cloud|95-Cloud|GF1[- ]WHU|L8[- ]Biome|SPARCS|WHU[- ]?(cloud|CD)|HRC_WHU",
    "SpaceNet": r"SpaceNet", "Landslide4Sense": r"Landslide4Sense|GVLM", "MADOS": r"\bMADOS\b|M4D",
    "ISPRS(generic)": r"ISPRS (2D|semantic labeling|benchmark)", "Gaofen": r"Gaofen|GF-2",
}
DATASETS = {k: re.compile(v, I) for k, v in DATASETS.items()}
RX_DISJ = re.compile(r"spatially[- ]disjoint|disjoint (training|train|sample|set|region|split|partition)|non-?overlapping "
    r"(training|region|area|split|sample)|without (spatial )?overlap|(official|standard|fixed|predefined|pre-defined|"
    r"default|public(ly available)?|benchmark) (training[- ]and[- ]test\w*|train\w*/test|split|partition|training (set|samples|data))|"
    r"training and test(ing)? (sets|samples|data) (are|were) (officially provided|provided (officially|as (the |a )?(benchmark|predefined|disjoint))|predefined|fixed|officially)|"
    r"follow\w* (the )?(official|standard|previous|common|prior)[^.]{0,40}(split|setting|protocol|partition)|"
    r"tiles? (with )?(ids?|numbered|No\.)|\d[\d,]*\s+training(?: images| samples)?\s*(?:,|and)\s*\d[\d,]*\s+(?:validation|test)|"
    r"training, validation,? and testing subsets? (is|are) \d|\d+ (images|tiles|scenes)[^.]{0,30}(for|as|in) (the )?train\w*[^.]{0,60}\d+ "
    r"(images|tiles|scenes)?[^.]{0,20}(for|as) (the )?(test|validation)|for training[^.]{0,40}remaining[^.]{0,30}(tiles|images) for test", I)
RX_RAND = re.compile(r"random(ly)? (select|chose|chosen|sampl|split|divid|pick|assign|partition|extract|allocat)|"
    r"random (split|sampling|selection|partition|division)", I)
RX_LEAK = re.compile(r"(data|information|label|test[- ]set) leak|overlap(ping)? between (the )?train\w* and test|"
    r"spatial (auto-?)?correlation between", I)
NUM = {"two": 2, "three": 3, "five": 5, "ten": 10, "twenty": 20, "four": 4, "six": 6, "eight": 8}
RX_RUNS = re.compile(r"\b(\d{1,2}|two|three|four|five|six|eight|ten|twenty)\s+(independent |repeated |random |separate |"
    r"different )*(runs|trials|repetitions|random seeds|seeds)\b|repeated\s+(\d{1,2}|five|ten|three)\s+times|"
    r"averaged over\s+(\d{1,2}|five|ten|three)", I)
RX_MSTD = re.compile(r"±|standard deviation|mean and std|\bstd\b", I)
RX_PAR = re.compile(r"\bParams?\b|parameter quantity|#\s?Param|number of (trainable |model |learnable )?parameters|parameters? \((M|K)\)|"
    r"\d+(\.\d+)?\s?(M|K|million) (trainable )?parameters|parameter count", I)
RX_FLOP = re.compile(r"\b[GMT]?FLOPs\b|\bFLOPS\b|\bG?MACs\b|multiply[- ](accumulate|add)", I)
RX_LAT = re.compile(r"(?-i:\bFPS\b)|latency|inference (time|speed)|throughput|running time|test(ing)? time|frames per second|"
    r"ms/(image|img)|images?/s\b|speed \(", I)
RX_MEM = re.compile(r"(GPU )?memory (usage|consumption|footprint|cost|occupancy|overhead|requirement)|peak (GPU )?memory|"
    r"\bVRAM\b|\bMem(ory)?\s?\((G|M)i?B\)", I)
RX_PROF = re.compile(r"\b(thop|fvcore|ptflops|calflops|torchprofile|torchinfo|torchstat|deepspeed|FlopCountAnalysis|"
    r"get_model_complexity_info|mmengine|mmcv)\b", I)
RX_KCAV = re.compile(r"selective_scan|mamba_ssm|CUDA kernel|\bTriton\b|scan kernel|uncounted|not (be )?counted|custom op", I)
RX_FLOPW = re.compile(r"\b[GMT]?FLOPs\b|\bG?MACs\b", I)
RX_PM = re.compile(r"±|\+/-")
RX_METRIC = re.compile(r"\bOA\b|\bAA\b|mIoU|\bF1\b|kappa|accuracy|%|\bIoU\b", I)
RX_SEEDW = re.compile(r"\bseeds?\b|\bruns\b|repeat\w*|average of \d+|averaged over", I)
RX_OFFSEG = re.compile(r"(Potsdam|Vaihingen|LoveDA|OpenEarthMap|UAVid|FloodNet|DeepGlobe|iSAID)[^.]{0,220}("
    r"\b(24|14|16|17|23|22|38|2522|1669|1796)\b\s*(images|tiles|for|patches)|official|standard|default|predefined|"
    r"train(ing)?[, ]+val(idation)?[, ]+(and )?test|benchmark split)", I)
RX_INFRA = re.compile(r"pavement|concrete|bridge|crack", I)
RX_KERN = re.compile(r"(selective[- ]scan|scan (operation|kernel|operator)|CUDA (kernel|operator|implementation)|"
    r"custom (kernel|operator))[^.]{0,120}\b(G?FLOPs|MACs)|\b(G?FLOPs|MACs)\b[^.]{0,120}(selective[- ]scan|scan "
    r"(operation|kernel|operator)|CUDA (kernel|operator)|custom (kernel|operator))", I)
RX_URL = re.compile(r"https?://(?:www\.)?(?:github\.com|gitee\.com|gitlab\.com|huggingface\.co|codeocean\.com)/[\w.\-]+/[\w.\-]+", I)
LIB_REPOS = re.compile(r"pytorch-grad-cam|Junjue-Wang/LoveDA|depthwise-conv-pytorch|Pointwise-Convolutional-Neural-Network|state-spaces/mamba|hustvl/Vim|MzeroMiko/VMamba|pytorch/|Lyken17|facebookresearch|open-mmlab|"
    r"huggingface\.co/(docs|datasets)|ultralytics|google-research|microsoft/Swin", I)
SCAN = {
    "1D-spectral": re.compile(r"spectral[- ](scan|sequence|token|mamba|ssm|dimension modeling)|band[- ]wise (scan|sequence|token)|"
                              r"along the spectral (dimension|axis)|spectral[- ]wise scan", I),
    "2D-bi/cross(SS2D)": re.compile(r"\bSS2D\b|cross[- ]scan|four[- ](direction|scanning|routes)|bi-?directional (scan|mamba|ssm)|"
                                    r"2D[- ]selective", I),
    "3D-spectral-spatial": re.compile(r"3D[- ](selective|scan|ss|mamba|spectral)|three[- ]dimensional (scan|selective)|"
                                      r"spectral[- ]spatial (scan|mamba|ssm|token)|spatial[- ]spectral (scan|mamba|ssm)", I),
    "multi-dir/spiral": re.compile(r"spiral|zig-?zag|multi[- ]direction|omni-?direction|cent(er|re)[- ](first|focused|"
                                   r"oriented|out)|diagonal scan|eight[- ]direction|hilbert", I),
}
RX_VANILLA = re.compile(r"flatten\w*[^.]{0,60}(sequence|tokens|patches)|raster[- ]?(scan|order)|sequence of (patches|tokens)|"
                        r"(patch|image|visual) tokens|token sequence|vanilla (mamba|SSM)|(mamba|SSM|VSS) (block|layer|encoder)s?", I)
RX_NOTRAND = re.compile(r"qualitative|visualiz|from the .{0,40}test set|randomly selected (?:five|\d) images|further verify", I)
# measured GPU memory only (not hardware specs or background prose)
RX_MEM_STRONG = re.compile(r"peak (GPU )?memory|\bVRAM\b|gpustat|\bMem(o|ory)?\s*\((?:M|G)i?B\)", I)
RX_MEM_WEAK = re.compile(r"(GPU )?memory (usage|footprint|consumption)", I)
RX_MEM_NUM = re.compile(r"\d+(\.\d+)?\s*(MB|GB|MiB|GiB)\b|FLOPs|Params|(?-i:\bFPS\b)", I)
RX_HW = re.compile(r"RTX|GTX|Tesla|A100|V100|A6000|3090|4090|NVIDIA|graphics card", I)
RX_LAT_NUM = re.compile(r"\d+(\.\d+)?\s*(ms|s|sec|seconds|FPS|img/s|images/s)\b|FLOPs|Params|(?-i:\bFPS\b)\s*[\(\d]", I)
def find_lat(t):
    for m in RX_LAT.finditer(t):
        if RX_LAT_NUM.search(t[max(0, m.start() - 100): m.end() + 100]): return m
    return None

def find_vram(t):
    for rx, need_num in ((RX_MEM_STRONG, False), (RX_MEM_WEAK, True)):
        for m in rx.finditer(t):
            if RX_HW.search(t[max(0, m.start() - 40): m.end() + 40]): continue
            if need_num and not RX_MEM_NUM.search(t[max(0, m.start() - 100): m.end() + 100]): continue
            return m
    return None
RX_SURV_T = re.compile(r"survey|review|future directions|paradigms", I)
RX_SURV_A = re.compile(r"(this|our) (paper|article|work|study) (presents|provides|offers|is) (a|an) (comprehensive |systematic |"
                       r"thorough )?(survey|review)|we (comprehensively |systematically )?(survey|review) (the|recent)", I)
EXPLICIT_DUP = {"10.1109/tgrs.2026.3739973": "duplicate_record(journal_record_of_included_preprint)"}  # different author list; the audited text is arXiv:2404.08489
RX_HYB = re.compile(r"(CNN|convolution\w*|transformer|self-attention|attention)[^.]{0,80}(mamba|SSM|state space)|"
                    r"(mamba|SSM|state space)[^.]{0,80}(CNN|convolution|transformer|attention)|hybrid", I)

def snip(text, m, w=70):
    s = text[max(0, m.start() - w): m.end() + w]
    return re.sub(r"\s+", " ", s).strip()[:170]

def first(rx, text):
    m = rx.search(text); return (m, snip(text, m)) if m else (None, "")

# ---------------- download + text ----------------
STATUS_F = D / "download_status.json"
STATUS = json.loads(STATUS_F.read_text(encoding="utf-8")) if STATUS_F.exists() else {}

NEW_FETCH = []
def fetch_pdf(row):
    prev = STATUS.get(row["title"])
    if prev and prev != "ok" and not OFFLINE: return None, prev        # known failure: do not re-request
    path, st = _fetch_pdf(row)
    if st == "ok": NEW_FETCH.append(row["title"])
    if st not in ("cached", "not_cached_offline"): STATUS[row["title"]] = st
    if st == "not_cached_offline" and row["title"] in STATUS: st = STATUS[row["title"]]
    elif st == "not_cached_offline": st = "not_attempted_offline"
    return path, st

def _fetch_pdf(row):
    stem = re.sub(r"[^\w]", "_", (row["arxiv"] or row["doi"] or row["title"]))[:60]
    path = PDF / f"{row['task']}_{stem}.pdf"
    if path.exists() and path.stat().st_size > 20000: return path, "cached"
    if OFFLINE: return None, "not_cached_offline"
    urls = []
    if row["arxiv"]: urls.append(f"https://arxiv.org/pdf/{row['arxiv']}")
    if row["pdf"] and row["pdf"] not in urls: urls.append(row["pdf"])
    why = "no_url"
    for u in urls:
        r = get(u, allow_redirects=True)
        if "arxiv.org" in u: time.sleep(3.1)
        if r is None: why = "network_error"; continue
        if r.status_code != 200: why = f"http_{r.status_code}"; continue
        if not r.content[:5].startswith(b"%PDF"): why = "not_pdf(html/landing)"; continue
        path.write_bytes(r.content); return path, "ok"
    return None, why

def body_text(path):
    doc = fitz.open(path)
    if doc.page_count < 4: return None, [], "too_short"
    txt = "\n".join(p.get_text() for p in doc)
    links = [l.get("uri", "") for p in doc for l in p.get_links() if l.get("uri")]
    refs = [m.start() for m in re.finditer(r"\n\s*(References|REFERENCES|Bibliography)\s*\n", txt)]
    cut = refs[-1] if refs and refs[-1] > len(txt) * 0.4 else len(txt)
    return re.sub(r"\s+", " ", txt[:cut]), links, "ok"

def eligible(task, t, title=""):
    if RX_SURV_T.search(title) or RX_SURV_A.search(t[:2500]): return "ft_survey_not_method"
    n_ssm, n_rs, n_med = len(RX_SSM.findall(t)), len(RX_RS.findall(t)), len(RX_MED.findall(t))
    if n_ssm < 3: return "ft_ssm_not_central"
    if n_rs < 5: return "ft_not_remote_sensing"
    if n_med > n_rs / 2: return "ft_medical"
    if task == "cls":
        if len(re.findall(r"classif", t, I)) < 3 or not re.search(r"hyperspectral|multispectral|multi-?source|LiDAR", t, I):
            return "ft_not_pixel_classification"
        if re.search(r"scene classification", t[:3000], I): return "ft_scene_classification"
    else:
        if len(re.findall(r"segment", t, I)) < 3: return "ft_not_segmentation"
        if RX_INFRA.search(title): return "ft_infrastructure_inspection_not_EO"
        if re.search(r"dehaz|denois|super[- ]?resolution|cloud removal|ground[- ]based", t[:600], I): return "ft_restoration_or_ground_based"
    if not any(rx.search(t) for rx in DATASETS.values()): return "ft_no_standard_dataset"
    return "ok"

def audit(row, t, links):
    ev, a = {}, {}
    a["task"] = "HSI/MSI classification" if row["task"] == "cls" else "RS semantic segmentation"
    mods = []
    if re.search(r"hyperspectral", t, I): mods.append("HSI")
    if re.search(r"multispectral", t, I): mods.append("MSI")
    if re.search(r"LiDAR|\bDSM\b|multi-?source|multimodal", t, I): mods.append("multisource")
    if re.search(r"\bSAR\b|synthetic aperture", t, I): mods.append("SAR")
    if row["task"] == "seg" and not mods: mods.append("VHR-optical")
    a["modality"] = "+".join(mods) or "NR"
    meth = t[: int(len(t) * 0.6)]
    a["scan"] = "+".join(k for k, rx in SCAN.items() if rx.search(meth)) or "NR"
    if a["scan"] == "NR":
        mv, sv = first(RX_VANILLA, meth)
        if mv: a["scan"] = "1D-raster/vanilla-SSM"; ev["scan:1D-raster/vanilla-SSM"] = sv
    if RX_HYB.search(t[:4000]): a["scan"] += "+hybrid"
    for k, rx in SCAN.items():
        m, s = first(rx, meth)
        if m: ev[f"scan:{k}"] = s
    a["datasets"] = ";".join(k for k, rx in DATASETS.items() if rx.search(t)) or "NR"
    md, sd = first(RX_DISJ, t); ml, sl = first(RX_LEAK, t)
    mr, sr = None, ""
    for m in RX_RAND.finditer(t):
        if not RX_NOTRAND.search(t[max(0, m.start() - 80): m.end() + 80]): mr, sr = m, snip(t, m); break
    if not md and row["task"] == "seg":
        md, sd = first(RX_OFFSEG, t)
    a["split"] = ("mixed" if md and mr else "disjoint/official" if md else "random" if mr else "NR")
    a["leakage_note"] = "Y" if ml else "N"
    ev.update({k: v for k, v in (("split_disjoint", sd), ("split_random", sr), ("leakage", sl)) if v})
    runs = []
    for m in RX_RUNS.finditer(t):
        g = next(x for x in m.groups() if x and (x.isdigit() or x.lower() in NUM))
        n = int(g) if g.isdigit() else NUM[g.lower()]
        if 2 <= n <= 30: runs.append(n); ev.setdefault("runs", snip(t, m))
    mm, sm = None, ""
    for m in RX_PM.finditer(t):          # ± only counts next to a metric or a seed/run phrase
        w = t[max(0, m.start() - 60): m.end() + 60]
        if RX_METRIC.search(w) or RX_SEEDW.search(w): mm, sm = m, snip(t, m); break
    if not mm:
        for m in re.finditer(r"standard deviation|mean and std", t, I):
            w = t[max(0, m.start() - 80): m.end() + 80]
            if RX_METRIC.search(w) or RX_SEEDW.search(w): mm, sm = m, snip(t, m); break
    a["runs"] = max(runs) if runs else "NR"; a["mean_std"] = "Y" if mm else "N"
    a["multi_seed"] = "Y" if runs or mm else "N"
    if sm: ev["mean_std"] = sm
    for key, rx in (("params", RX_PAR), ("flops", RX_FLOP), ("kernel_note", RX_KERN)):
        m, s = first(rx, t); a[key] = "Y" if m else "N"
        if s: ev[key] = s
    ml2 = find_lat(t); a["latency"] = "Y" if ml2 else "N"
    if ml2: ev["latency"] = snip(t, ml2)
    mv = find_vram(t); a["vram"] = "Y" if mv else "N"
    if mv: ev["vram"] = snip(t, mv)
    if a["kernel_note"] == "N":           # caveat phrase within 200 chars of a FLOPs/MACs mention
        for m in RX_KCAV.finditer(t):
            if RX_FLOPW.search(t[max(0, m.start() - 200): m.end() + 200]):
                a["kernel_note"] = "Y"; ev["kernel_note"] = snip(t, m); break
    mp, sp = first(RX_PROF, t); a["profiler"] = mp.group(1) if mp else "NR"
    if sp: ev["profiler"] = sp
    # code: prefer a repo URL that appears near "code/available/implementation" in the body, else first non-library link
    cands = []
    for m in RX_URL.finditer(t):
        u = m.group(0).rstrip(".")
        if LIB_REPOS.search(u): continue
        near = re.search(r"code|available|implementation|release|github", t[max(0, m.start() - 250): m.start()], I)
        cands.append((0 if near else 1, u, snip(t, m)))
    for u in links:
        if RX_URL.match(u) and not LIB_REPOS.search(u): cands.append((2, RX_URL.match(u).group(0), "pdf hyperlink: " + u))
    cands.sort(key=lambda x: x[0])
    a["code"] = "Y" if cands else "N"; a["code_url"] = cands[0][1] if cands else ""
    if cands: ev["code"] = cands[0][2]
    return a, ev

# ---------------- bib ----------------
def bib_key(entry_title, author, year):
    w = next((x for x in re.findall(r"[A-Za-z]+", entry_title) if len(x) > 3), "x").lower()
    return f"{re.sub(r'[^A-Za-z]', '', author or 'anon').lower()}{year}{w}"

def crossref_bib(doi):
    if doi.lower().startswith("10.48550/arxiv."): return None        # handled via arXiv API
    r = get(f"https://api.crossref.org/works/{doi}/transform/application/x-bibtex")
    if not r or r.status_code != 200 or not r.text.strip().startswith("@"):   # DataCite etc. via content negotiation
        r = get(f"https://doi.org/{doi}", headers={**UA, "Accept": "application/x-bibtex"})
    return _fix(r, doi)

def _fix(r, doi):
    if not r or r.status_code != 200 or not r.text.strip().startswith("@"): return None
    b = r.text.strip()
    au = re.search(r"author\s*=\s*\{([^,}]+)", b); yr = re.search(r"year\s*=\s*\{?(\d{4})", b)
    ti = re.search(r"title\s*=\s*\{(.+?)\},?\s*\n", b, re.S)
    key = bib_key(ti.group(1) if ti else doi, au.group(1).split()[-1] if au else "", yr.group(1) if yr else "")
    return re.sub(r"^@(\w+)\{[^,]*,", lambda m: "@" + m.group(1) + "{" + key + ",", b, count=1), (ti.group(1) if ti else "")

def arxiv_bibs(ids):
    out = {}
    for i in range(0, len(ids), 40):
        r = get("http://export.arxiv.org/api/query", params={"id_list": ",".join(ids[i:i + 40]), "max_results": 40})
        time.sleep(3.1)
        if not r or r.status_code != 200: continue
        for e in ET.fromstring(r.content).findall(ATOM + "entry"):
            aid = re.sub(r"v\d+$", "", e.find(ATOM + "id").text.rsplit("/abs/", 1)[-1])
            title = " ".join(e.find(ATOM + "title").text.split())
            auth = [a.find(ATOM + "name").text for a in e.findall(ATOM + "author")]
            yr = e.find(ATOM + "published").text[:4]
            key = bib_key(title, auth[0].split()[-1] if auth else "", yr)
            out[aid] = (f"@misc{{{key},\n title = {{{title}}},\n author = {{{' and '.join(auth)}}},\n year = {{{yr}}},\n"
                        f" eprint = {{{aid}}},\n archivePrefix = {{arXiv}},\n url = {{https://arxiv.org/abs/{aid}}}\n}}", title)
    return out

# Core datasets, protocol-pitfall and SSM foundation references (resolved + title-checked against Crossref/arXiv below)
EXTRA_DOI = {
    "10.4231/R7RX991C": "Indian Pines (Baumgardner et al.)",
    "10.5194/isprsannals-I-3-293-2012": "ISPRS Potsdam/Vaihingen benchmark (Rottensteiner et al.)",
    "10.1109/JSTARS.2014.2305441": "Houston 2013 / DFC2013 (Debes et al.)",
    "10.1109/JSTARS.2019.2911113": "Houston 2018 / DFC2018 (Xu et al.)",
    "10.1016/j.rse.2020.112012": "WHU-Hi (Zhong et al.)",
    "10.1016/j.isprsjprs.2020.05.009": "UAVid (Lyu et al.)",
    "10.1109/TGRS.2016.2616489": "sampling strategy pitfall (Liang et al.)",
    "10.1109/LGRS.2019.2895697": "validating HSI segmentation pitfall (Nalepa et al.)",
}
EXTRA_ARXIV = {"2312.00752": "Mamba", "2401.09417": "Vision Mamba", "2401.10166": "VMamba",
               "2110.08733": "LoveDA", "1905.12886": "iSAID", "2210.10732": "OpenEarthMap"}

def build_bib(table):
    bibs, miss, titles = [], [], {}
    anchors = json.loads((D / "anchor_surveys.json").read_text(encoding="utf-8"))
    dois = [x["doi"] for x in table if x["doi"]] + [a["doi"] for a in anchors if a["doi"]] + list(EXTRA_DOI)
    for doi in dict.fromkeys(dois):
        res = crossref_bib(doi)
        if res: bibs.append(res[0]); titles[doi] = res[1]
        else: miss.append(doi)
        time.sleep(0.2)
    ax = [x["arxiv"] for x in table if x["arxiv"] and not x["doi"]] + list(EXTRA_ARXIV) + \
         [d.split("arxiv.", 1)[1] for d in dois if d.lower().startswith("10.48550/arxiv.")]
    got = arxiv_bibs(list(dict.fromkeys(ax)))
    for aid in dict.fromkeys(ax):
        if aid in got: bibs.append(got[aid][0]); titles[aid] = got[aid][1]
        else: miss.append("arXiv:" + aid)
    (D / "refs.bib").write_text("\n\n".join(bibs) + "\n", encoding="utf-8")
    (D / "refs_check.json").write_text(json.dumps({"unresolved": miss, "resolved_titles": {**{k: titles.get(k, "") for k in EXTRA_DOI},
        **{k: titles.get(k, "") for k in EXTRA_ARXIV}}}, indent=1, ensure_ascii=False), encoding="utf-8")
    return bibs, miss

def main():
    rows = list(csv.DictReader(open(D / "audit_candidates.csv", encoding="utf-8")))
    ft_log, table, evidence, seen_code = [], [], {}, set()
    for task in ("cls", "seg"):
        pool = sorted([r for r in rows if r["task"] == task],
                      key=lambda r: (-float(r["cpy"] or 0), 0 if r["arxiv"] else 1))[:POOL[task]]
        valid, seen = 0, set()
        for rank, r in enumerate(pool, 1):
            keys = {k for k in (r["arxiv"], r["doi"]) if k}
            if keys & seen: ft_log.append([task, rank, r["title"], "duplicate_record(skipped)"]); continue
            seen |= keys
            if r["doi"] in EXPLICIT_DUP: ft_log.append([task, rank, r["title"], EXPLICIT_DUP[r["doi"]]]); continue
            if valid >= TARGET: ft_log.append([task, rank, r["title"], "not_needed(target_reached)"]); continue
            path, st = fetch_pdf(r)
            if not path: ft_log.append([task, rank, r["title"], "not_retrieved:" + st]); continue
            try: t, links, st = body_text(path)
            except Exception as e: t, links, st = None, [], f"parse_error:{type(e).__name__}"
            if not t: ft_log.append([task, rank, r["title"], "not_retrieved:" + st]); continue
            why = eligible(task, t, r["title"])
            if why != "ok": ft_log.append([task, rank, r["title"], "excluded:" + why]); continue
            a, ev = audit(r, t, links)
            cu = a["code_url"].lower().rstrip("/").removesuffix(".git")
            if cu and cu in seen_code: ft_log.append([task, rank, r["title"], "duplicate_record(same_code_repo)"]); continue
            if cu: seen_code.add(cu)
            pid = r["arxiv"] and f"arXiv:{r['arxiv']}" or r["doi"]
            table.append({"id": pid, "rank": rank, "year": r["year"], "title": r["title"], "venue": r["venue"],
                          "doi": r["doi"], "arxiv": r["arxiv"], **a})
            evidence[pid] = ev; valid += 1
            ft_log.append([task, rank, r["title"], "included"])
        log(task, "valid", valid)

    log("NEW_FETCH", len(NEW_FETCH), NEW_FETCH)
    STATUS_F.write_text(json.dumps(STATUS, indent=1, ensure_ascii=False), encoding="utf-8")
    cols = list(table[0].keys())
    with open(D / "audit_table.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, cols); w.writeheader(); w.writerows(table)
    (D / "audit_evidence.json").write_text(json.dumps(evidence, indent=1, ensure_ascii=False), encoding="utf-8")
    with open(D / "fulltext_log.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["task", "rank", "title", "outcome"]); w.writerows(ft_log)

    # ---- PRISMA full-text stage ----
    pr = json.loads((D / "prisma_counts.json").read_text(encoding="utf-8"))
    oc = Counter(x[3] for x in ft_log)
    sought = sum(v for k, v in oc.items() if not k.startswith(("not_needed", "duplicate")))
    pr["fulltext"] = {
        "ranked_pool_per_task": POOL, "reports_sought": sought,
        "not_retrieved": {k.split(":", 1)[1]: v for k, v in oc.items() if k.startswith("not_retrieved")},
        "assessed_for_eligibility": sum(v for k, v in oc.items() if k.startswith(("excluded", "included"))),
        "excluded": {k.split(":", 1)[1]: v for k, v in oc.items() if k.startswith("excluded")},
        "duplicates_removed": {k: v for k, v in oc.items() if k.startswith("duplicate")},
        "included": oc["included"], "included_cls": sum(1 for x in table if x["task"].startswith("HSI")),
        "included_seg": sum(1 for x in table if x["task"].startswith("RS")),
        "not_needed_after_target": oc.get("not_needed(target_reached)", 0)}
    (D / "prisma_counts.json").write_text(json.dumps(pr, indent=1), encoding="utf-8")

    # ---- refs.bib ----
    if OFFLINE or "--no-bib" in sys.argv:
        bibs = [l for l in open(D / "refs.bib", encoding="utf-8") if l.startswith("@")]; miss = ["(bib not rebuilt)"]
    else:
        bibs, miss = build_bib(table)

    # ---- compact summary ----
    N = len(table); fc = pr["fulltext"]
    pct = lambda f: f"{100 * sum(1 for x in table if f(x)) / max(N, 1):.0f}%"
    print(f"FULLTEXT  sought={fc['reports_sought']} not_retrieved={sum(fc['not_retrieved'].values())} "
          f"{fc['not_retrieved']}")
    print(f"          assessed={fc['assessed_for_eligibility']} excluded={sum(fc['excluded'].values())} {fc['excluded']}")
    print(f"INCLUDED  N={N} (cls={fc['included_cls']}, seg={fc['included_seg']})")
    for lab, sub in (("ALL", table), ("CLS", [x for x in table if x["task"].startswith("HSI")]),
                     ("SEG", [x for x in table if x["task"].startswith("RS")])):
        n = max(len(sub), 1); c = lambda f: f"{100 * sum(1 for x in sub if f(x)) / n:.0f}%"
        print(f"{lab:<4} split: random={c(lambda x: x['split']=='random')} disjoint/official={c(lambda x: x['split']=='disjoint/official')} "
              f"mixed={c(lambda x: x['split']=='mixed')} NR={c(lambda x: x['split']=='NR')} leak-note={c(lambda x: x['leakage_note']=='Y')}")
        print(f"     multi-seed={c(lambda x: x['multi_seed']=='Y')} (runs stated={c(lambda x: x['runs']!='NR')}) "
              f"params={c(lambda x: x['params']=='Y')} FLOPs={c(lambda x: x['flops']=='Y')} latency={c(lambda x: x['latency']=='Y')} "
              f"VRAM={c(lambda x: x['vram']=='Y')} profiler={c(lambda x: x['profiler']!='NR')} kernel-note={c(lambda x: x['kernel_note']=='Y')} "
              f"code={c(lambda x: x['code']=='Y')}")
    print("SCAN      " + " ".join(f"{k}={v}" for k, v in Counter(s for x in table for s in x["scan"].split("+")).most_common()))
    print(f"BIB       entries={len(bibs)} unresolved={len(miss)} {miss[:6]}")

if __name__ == "__main__":
    main()
