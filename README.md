# Ingredient Safety Agent

An agentic AI system that reads a product's ingredient label from a photo and checks each ingredient against known carcinogen classifications. It is built with a LangGraph state graph, grounded in a versioned knowledge base, and evaluated against a ground truth that does not use its own matching method.

**Status:** v1 complete. The Cloud Run deployment was taken down after the GCP free trial ended; the evaluation evidence is in this repo (see [Evaluation](#evaluation)). It still runs locally with your own API keys.

---

## What it does

```
Photo -> Vision extraction (Groq) -> Normalisation -> Knowledge base lookup (Pinecone)
                                                              |
                          +-----------------------------------+-----------------------------------+
                          v                                                                       v
                Confirmed match (KB hit)                                        Reasoning node (no direct match)
                          +-----------------------------------+-----------------------------------+
                                                              v
                                              Confidence-labelled report
```

- A vision model (Groq, `qwen/qwen3.8-27b`, JSON mode) extracts the ingredient list from the photo.
- All ingredient names are embedded in one batch (`all-MiniLM-L6-v2`) and matched against the knowledge base with a 0.80 cosine-similarity threshold.
- A LangGraph conditional edge routes matched ingredients straight to the report and unmatched ones through a reasoning node. **In v1 that node is a placeholder** (see Known limitations).
- The report gives a plain summary, the flagged ingredients with a score and a confidence label, and a count of ingredients that were not evaluated.

## Tech stack

| Layer | Technology |
|---|---|
| Agent orchestration | LangGraph |
| Vision extraction | Groq (`qwen/qwen3.8-27b`) |
| Knowledge base | Pinecone (serverless, 384-dim, cosine) |
| Embeddings | sentence-transformers `all-MiniLM-L6-v2` |
| API | FastAPI (`/analyze`, `/health`, `/docs`) |
| Packaging | Docker |
| Deployment (taken down) | Google Cloud Run, GitHub Actions, GCP Workload Identity Federation |

## Knowledge base

- 392 entries from the IARC Monographs (Groups 1, 2A, 2B), parsed from IARC's published classification table (Volumes 1-123).
- Plus 3 manually verified additions from Volume 134 (Aspartame, Methyleugenol, Isoeugenol), for a total of 395.
- Each entry stores the chemical name, CAS registry number, IARC group, jurisdiction and source.

## Evaluation

The ground truth is built independently of the agent's own matching method, so the grader does not share the agent's blind spots:

1. Ingredients are extracted from each test photo.
2. Each name is resolved to a CAS registry number through the PubChem API.
3. That CAS number is checked for exact equality against the IARC table's CAS numbers.

Corpus: 20 product photos (edible and topical, expected positives and negatives). The photos are not included in this repository. `eval_ground_truth.json`, `eval_results.json` and `score_eval.py` are.

Results, scored on confirmed matches only (the reasoning node is a placeholder, so it is not scored):

| Metric | Value |
|---|---|
| Products scored | 13 of 20 (7 excluded: degraded by Groq free-tier rate limits) |
| True / false positives | 5 / 1 |
| False negatives | 2 |
| Precision | 0.833 |
| Recall | 0.714 |
| F1 | 0.769 |
| Warm latency (15 clean requests) | mean 3.87 s, median 3.71 s, p95 5.71 s |

Every error in the scored set has a known cause:

| Error | Case | Cause |
|---|---|---|
| False positive | Hydrochloric acid matched Dichloroacetic acid (0.825) | Short generic name; semantic collision above the threshold |
| False negative | Talc | Correct entry ranked first but scored 0.661, below the 0.80 gate |
| False negative | Alcohol / Ethanol | Correct entry ranked first but scored 0.661, below the 0.80 gate |

Raising the threshold does not fix this: a correct coal tar match scored 0.800 and the false positive scored 0.825, so any threshold that removes the false positive also removes the true positive.

This is a smoke test, not a benchmark: 13 products cannot support statistical claims. Precision, recall and latency were measured on `qwen/qwen3.6-27b` against the Cloud Run deployment before it was shut down; the vision model was later changed to `qwen3.8-27b` and the evaluation was not re-run.

## Known limitations

- **IARC data is a snapshot.** The bulk source covers Volumes 1-123, plus three manual Volume 134 additions. IARC's current list is rendered by JavaScript and has no accessible data endpoint, so a live refresh would need a headless browser.
- **Exposure route and use context are not modelled.** Titanium dioxide's Group 2B classification rests on inhalation evidence, and the talc entry is specific to perineal use. The agent reports them literally, and the ground truth is mechanical (the CAS number is on the list), not context-aware.
- **Short generic names can evade semantic matching** because their embeddings are diluted against longer, qualifier-heavy entry names (see the errors above). A CAS-based verification step for borderline matches is the planned fix; it is not built.
- **The reasoning node is a placeholder.** It returns "not yet checked" for every unmatched ingredient. The INS/E-number decoder is also an empty stub, so coded ingredients are not decoded.
- **Cancer hazard only.** Irritants, allergens and interactions are not checked.
- **No fallback if the model ID is retired.** This happened twice during development.
- **Degraded responses return HTTP 200** with the error in the body; a production API should use 429 or 503.
- **One intermittent unhandled 500** on the longest ingredient list; root cause not isolated.
- **Not tested:** blurry photos and non-English labels.

## Roadmap

- **v2:** irritant, allergen and sensitizer data
- **v3:** shallow, rule-based interaction detection for known dangerous combinations
- **v4:** runtime gap-filling, resolving unmatched ingredients by CAS lookup and queueing KB updates

## Run it locally

```bash
git clone https://github.com/Akanshah520/VERIFY.git
cd VERIFY
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # add GROQ_API_KEY and PINECONE_API_KEY
python create_index.py          # one-time: create the Pinecone index
python populate_kb.py           # one-time: parse IARC and upload entries
python add_recent_entries.py    # one-time: add the Volume 134 entries
uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000/docs`. The Groq model ID may have changed since this was written; check Groq's current vision model list if requests fail with `model_not_found`.

## Project structure

```
app/
  main.py                 FastAPI entrypoint
  agent/
    state.py              shared state passed between nodes
    nodes.py              extract, normalise, lookup, reason, synthesise
    graph.py              LangGraph wiring and the conditional edge
create_index.py           create the Pinecone index
populate_kb.py            parse IARC, embed, upload
add_recent_entries.py     manual Volume 134 additions
check_product.py          CAS-based ground-truth checker
build_eval_set.py         build ground truth for one photo
run_eval_batch.py         build ground truth for the whole corpus
run_agent_eval.py         send the corpus to the agent
score_eval.py             score results against ground truth
measure_latency.py        latency measurement
.github/workflows/        CI/CD workflow (disabled)
Dockerfile
```

## Disclaimer

This tool checks ingredients against one limited set of carcinogen classifications. "No known carcinogens identified" means exactly that: it does not mean a product is safe. It is not medical or legal advice. Classification data is from the IARC Monographs; CAS lookups use PubChem.
