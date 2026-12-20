"""Stage 3: three vector figures (PDF) from prisma_counts.json, trend.csv and audit_table_verified.csv."""
import csv
from collections import Counter, defaultdict
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
import paperstats as ps

FIG = ps.ROOT / "paper" / "figures"; FIG.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "pdf.fonttype": 42, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.linewidth": 0.6})
# Okabe-Ito (colour-blind safe)
OI = {"blue": "#0072B2", "orange": "#E69F00", "green": "#009E73", "sky": "#56B4E9", "verm": "#D55E00",
      "purple": "#CC79A7", "yellow": "#F0E442", "grey": "#999999", "black": "#000000"}
C_CLS, C_SEG = OI["blue"], OI["orange"]
S = ps.compute()

def box(ax, x, y, w, h, text, fc="white", ec="#333333", fs=7.2, bold=False):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.008,rounding_size=0.012",
                                fc=fc, ec=ec, lw=0.7))
    ax.text(x, y, text, ha="center", va="center", fontsize=fs, weight="bold" if bold else "normal", linespacing=1.25)

def arrow(ax, x0, y0, x1, y1):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="-|>", lw=0.7, color="#333333",
                                                                     shrinkA=0, shrinkB=0, mutation_scale=7))

# ---------------- Fig 1: PRISMA ----------------
def fig1():
    p = ps.prisma(); ex = p["excluded_title_abstract"]; ft = p["fulltext"]
    fig, ax = plt.subplots(figsize=(7.0, 8.0)); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    L, R, W, WR, H = 0.29, 0.785, 0.47, 0.39, 0.072
    ys = [0.94, 0.815, 0.69, 0.565, 0.44, 0.315, 0.19, 0.065]
    main = [
        f"Records identified (2024–2026), total n = {p['identified_total']:,}\nOpenAlex {p['identified']['openalex']:,} · arXiv {p['identified']['arxiv']:,}"
        f" · Semantic Scholar {p['identified']['s2']:,}",
        f"Unique records screened (title/abstract)\nn = {p['screened']:,}",
        f"RS–SSM records included\nn = {p['included_rs_ssm']:,} ({p['methods']:,} methods, {p['surveys']} surveys)\n→ macro trend, Fig. 3a",
        f"Pixel classification + segmentation, SSM in title\nn = {p['audit_cls_seg']}",
        f"Open-access full text available\nn = {p['audit_eligible_oa']}",
        f"Ranked by citations/year (pools {ft['ranked_pool_per_task']['cls']} cls + {ft['ranked_pool_per_task']['seg']} seg)\n"
        f"walked until 25 valid per task · sought n = {ft['reports_sought']}",
        f"Full texts assessed for eligibility\nn = {ft['assessed_for_eligibility']}",
        f"Included in full-text audit\nN = {ft['included']} ({ft['included_cls']} classification, {ft['included_seg']} segmentation)",
    ]
    exl = {
        0: f"Duplicates removed\nn = {p['duplicates_removed']:,}",
        1: "Excluded n = {:,}\nSSM not central {}, no SSM term {}\nno RS term {}, peer-review records {}\nmedical {}, off-topic {}".format(
            sum(ex.values()), ex["ssm_not_central"], ex["no_ssm"], ex["no_rs"], ex["peer_review_record"], ex["medical"], ex["off_topic"]),
        2: f"Other tasks / no SSM in title\nn = {p['included_rs_ssm'] - p['audit_cls_seg']:,}",
        3: f"No OA full text\nn = {p['audit_no_oa_fulltext']}",
        4: f"Below walk cut-off (not needed) n = {ft['not_needed_after_target']}\n"
           f"Duplicate records n = {sum(ft['duplicates_removed'].values())}",
        5: "Not retrieved n = {}\nHTTP 403 {}, bot challenge {}, HTML page {}".format(
            sum(ft["not_retrieved"].values()), ft["not_retrieved"].get("http_403", 0), ft["not_retrieved"].get("http_202", 0),
            ft["not_retrieved"].get("not_pdf(html/landing)", 0)),
        6: "Excluded n = {}\nsurvey, infrastructure inspection,\nrestoration, medical, no standard\ndataset, not RS (1 each)".format(
            sum(ft["excluded"].values())),
    }
    stage = ["Identification", "Screening", "", "Eligibility", "", "Retrieval", "", "Included"]
    for i, (y, t) in enumerate(zip(ys, main)):
        box(ax, L, y, W, H if i not in (0, 5) else H + 0.012, t, fc="#EAF3FB" if i == 7 else "white", bold=(i == 7))
        if i < len(ys) - 1: arrow(ax, L, y - (H + (0.012 if i in (0, 5) else 0)) / 2, L, ys[i + 1] + H / 2 + (0.006 if i + 1 == 5 else 0))
        if stage[i]: ax.text(0.015, y, stage[i], rotation=90, ha="center", va="center", fontsize=7.5, color="#555555", weight="bold")
    for i, t in exl.items():
        yb = (ys[i] + ys[i + 1]) / 2
        h = 0.085 if i in (1, 6) else 0.06
        box(ax, R, yb, WR, h, t, fc="#F7F7F7", fs=6.6)
        ax.plot([L, R - WR / 2], [yb, yb], color="#333333", lw=0.7)
        arrow(ax, R - WR / 2 - 0.02, yb, R - WR / 2, yb)
    fig.savefig(FIG / "fig1_prisma.pdf", bbox_inches="tight"); plt.close(fig)

# ---------------- Fig 2: taxonomy ----------------
def fig2():
    fig, ax = plt.subplots(figsize=(7.2, 5.2)); ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    box(ax, 0.08, 0.5, 0.14, 0.12, f"Full-text\nRS–SSM corpus\nN = {S['n']}", fc="#EEEEEE", bold=True)
    tasks = [("cls", "HSI/MSI pixel\nclassification", C_CLS, 0.76), ("seg", "RS semantic\nsegmentation", C_SEG, 0.25)]
    for g, lab, col, yc in tasks:
        r = ps.group(g)
        box(ax, 0.27, yc, 0.15, 0.1, f"{lab}\nn = {len(r)}", fc=col + "33", ec=col, bold=True)
        arrow(ax, 0.15, 0.5, 0.195, yc)
        mods = Counter(ps.modality(x) for x in r).most_common()
        ym = [yc + 0.09 * (len(mods) - 1) / 2 - 0.09 * i for i in range(len(mods))]
        for (m, c), y in zip(mods, ym):
            box(ax, 0.50, y, 0.25, 0.07, f"{m}\nn = {c}", ec=col, fs=6.6)
            arrow(ax, 0.345, yc, 0.375, y)
        sc = Counter(t for x in r for t in ps.scans(x))
        items = [(ps.SCAN_LABEL[k], sc[k]) for k in ps.SCAN_ORDER if sc.get(k)]
        hyb = sum(1 for x in r if "hybrid" in x["scan"])
        y0 = yc + 0.195
        ax.text(0.665, y0 + 0.04, "Scan strategy (multi-label)", fontsize=7, weight="bold", color=col, ha="left")
        bw = 0.16 / max(c for _, c in items)
        for i, (lab2, c) in enumerate(items):
            y = y0 - 0.052 * i
            ax.text(0.665, y, lab2, fontsize=6.4, va="center", ha="left")
            ax.add_patch(plt.Rectangle((0.875, y - 0.014), bw * c * 0.5, 0.028, color=col, lw=0))
            ax.text(0.875 + bw * c * 0.5 + 0.006, y, str(c), fontsize=6.4, va="center")
        y = y0 - 0.052 * len(items) - 0.01
        ax.text(0.665, y, f"Hybrid CNN/Transformer + SSM: {hyb}  ·  pure SSM: {len(r) - hyb}", fontsize=6.4,
                va="center", ha="left", style="italic")
    fig.savefig(FIG / "fig2_taxonomy.pdf", bbox_inches="tight"); plt.close(fig)

# ---------------- Fig 3: trend + audit ----------------
def fig3():
    tr = defaultdict(Counter)
    for r in csv.DictReader(open(ps.D / "trend.csv", encoding="utf-8")): tr[r["period"]][r["task"]] += int(r["n"])
    periods = sorted(tr)
    order = [("cls", "Classification", C_CLS), ("seg", "Segmentation", C_SEG), ("cd", "Change detection", OI["green"]),
             ("det", "Detection", OI["purple"]), ("sr", "Super-resolution", OI["sky"]), ("pan", "Pan-sharpening/fusion", OI["verm"]),
             ("sar", "SAR (other)", OI["yellow"]), ("other", "Other", OI["grey"])]
    fig, (a, b) = plt.subplots(1, 2, figsize=(7.4, 3.3), gridspec_kw={"width_ratios": [1, 1.25], "wspace": 0.55})
    bottom = [0] * len(periods)
    for k, lab, col in order:
        v = [tr[p][k] for p in periods]
        a.bar(range(len(periods)), v, bottom=bottom, color=col, width=0.72, label=lab, lw=0)
        bottom = [x + y for x, y in zip(bottom, v)]
    for i, t in enumerate(bottom): a.text(i, t + 8, str(t), ha="center", fontsize=6.5)
    a.set_xticks(range(len(periods)))
    a.set_xticklabels([p.replace("H", "\nH") + ("*" if p == periods[-1] else "") for p in periods], fontsize=6.8)
    a.set_ylabel("RS–SSM method papers"); a.set_title(f"(a) Publication trend by task (n = {S['methods']:,})", fontsize=8, loc="left")
    a.legend(fontsize=6, frameon=False, loc="upper left", ncol=1)
    a.set_ylim(0, max(bottom) * 1.12)
    labels = [lab for _, lab, _ in ps.METRICS][::-1]; keys = [k for k, _, _ in ps.METRICS][::-1]
    y = range(len(keys)); h = 0.38
    vc = [S[f"cls-{k}-pct"] for k in keys]; vs = [S[f"seg-{k}-pct"] for k in keys]
    b.barh([i + h / 2 for i in y], vc, height=h, color=C_CLS, label=f"Classification (n = {S['cls-n']})")
    b.barh([i - h / 2 for i in y], vs, height=h, color=C_SEG, label=f"Segmentation (n = {S['seg-n']})")
    for i, (c, s_) in enumerate(zip(vc, vs)):
        b.text(c + 1.5, i + h / 2, f"{c}%", va="center", fontsize=6); b.text(s_ + 1.5, i - h / 2, f"{s_}%", va="center", fontsize=6)
    b.set_yticks(list(y)); b.set_yticklabels(labels, fontsize=6.8); b.set_xlim(0, 108); b.set_xlabel("Share of audited papers (%)")
    b.set_title(f"(b) Full-text reporting audit (N = {S['n']})", fontsize=8, loc="left")
    b.legend(fontsize=6, frameon=False, loc="lower right", bbox_to_anchor=(1.0, 0.13))
    fig.savefig(FIG / "fig3_trend_audit.pdf", bbox_inches="tight"); plt.close(fig)

if __name__ == "__main__":
    fig1(); fig2(); fig3(); print("figures:", sorted(p.name for p in FIG.glob("*.pdf")))
