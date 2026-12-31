# rs-ssm-audit

Code and data for the review *State space models for hyperspectral classification and remote sensing semantic segmentation: a full-text audit of efficiency and evaluation protocols* (Kousthub J V, Saurabh Lingam, Srinivasa Desikan K.E., Anil Kumar R; IIITDM Kurnool), manuscript in preparation.

The repository contains the PRISMA-guided harvesting and screening pipeline, the full-text audit rules, and the corrected audit table with a short evidence snippet for every positive flag.

## Contents

| Path | What it is |
|---|---|
| `scripts/stage1_harvest.py` | Harvest from OpenAlex, arXiv and Semantic Scholar; dedup; rule-based title/abstract screening; audit pool |
| `scripts/stage2_audit.py` | Open-access PDF retrieval (no access-control bypass), full-text eligibility, ten-field rule-based audit |
| `scripts/apply_overrides.py` | Merges `data/manual_overrides.csv` into `data/audit_table_verified.csv` |
| `scripts/verify_view.py` | Builds the field-by-field view used for the 15-paper verification sample |
| `scripts/paperstats.py`, `stage3_figures.py`, `stage4_build.py` | Aggregate statistics, figures and LaTeX tables used in the article |
| `data/audit_table_verified.csv` | Final audit table (N = 50): one row per paper, ten rubric fields |
| `data/audit_evidence.json` | Evidence snippet per positive flag, for checking against the PDF |
| `data/manual_overrides.csv` | Field-level corrections with a reason for each, plus scan and modality labels made with a large language model |
| `data/spotcheck_result.json` | Result of the stratified 15-paper check: first pass with a large language model, then all ten fields checked against the PDFs by S. Lingam |
| `data/label_review.json` | The other 35 papers, whose scan, hybrid, modality, repeated-runs and split labels were proposed by a language model and checked against the PDFs by the authors |
| `data/prisma_counts.json`, `data/fulltext_log.csv` | PRISMA counts and the per-record full-text log |
| `data/screened_included.csv`, `data/audit_candidates.csv`, `data/trend.csv` | Screened corpus (metadata only), ranked audit pool, half-yearly trend |

## Audit rubric

Split protocol, leakage discussion, multi-seed reporting, parameters, FLOPs/MACs, measured latency, measured GPU memory, FLOP profiler named, scan-kernel FLOP note, code link. See Sect. 2 of the article for the exact definitions.

## Reproducing

```
pip install pymupdf requests matplotlib
python scripts/stage1_harvest.py --refresh   # re-queries the APIs; results drift as the indexes grow
python scripts/stage2_audit.py
python scripts/apply_overrides.py
python scripts/paperstats.py
```

The raw harvest (with abstracts) and the PDFs are not redistributed; the scripts re-create them from the public APIs and open-access sources. Counts in the article are from the December 2026 harvest.

## License

Code: MIT (see `LICENSE`). Data tables: CC BY 4.0. Evidence snippets are short quotations from the cited articles, included for verification.
