# VERIFY: ingredient hazard checker

Take a photo of a food or cosmetic label and see which ingredients are on the International Agency for Research on Cancer (IARC) hazard list, and what that listing means.

![VERIFY checking a sunscreen label](docs/screenshot.png)

## How it works

```mermaid
flowchart LR
    A[Photo] --> B[Vision model reads the label]
    B --> D[Match exact names, synonyms and codes]
    P[Pasted list] --> D
    D -->|some names left| E[Suggest likely misreadings]
    D -->|all matched| F[Report]
    E --> F
    F -.->|fix a misread name| D
```

LangGraph runs the steps. The AI model only reads the label. Plain code decides what is on the list, so the same names always give the same answer.

**The app never says "safe".** If a name isn't on the list, it says so. If the photo is too blurry, it asks for a better one. When Groq's free limit is reached, it waits and tries again.

## What changed from v1

v1 matched names with embeddings in Pinecone. When I compared its results with the label photos, I found three problems:

1. **It cleared a coal tar shampoo.** The vision model missed the coal tar, and the app showed "✅ No known carcinogens identified".
2. **The test shared the app's mistakes.** The same vision model read the photos for both the app and the answer key, so that miss was scored as correct.
3. **Similar wording is not the same chemical.** "Hydrochloric acid" matched "Dichloroacetic acid", while "Talc" and "Alcohol" were missed.

v2 uses an answer key read from the photos, matches exact names and synonyms, and has no "safe" result. With about 400 entries, a lookup table is more accurate here than a vector database, and there is one less service to run.

## Results

| Test | Products | Precision | Recall |
|---|---|---|---|
| v1, as it ran | 13 | 0.83 | 0.56 |
| v2 matching, using the same names v1 read | 13 | 1.00 | 0.89 |

v1 reported a recall of 0.71 against its old answer key. The other 7 of the 20 products are left out because v1 hit a rate limit on them.

Read these numbers with care:

- The synonyms were written with these 20 products in view. A fair score needs new photos.
- The second row tests matching only. The new label-reading prompt has not been scored yet.
- 13 products is a small test.

Run it yourself with `python eval/score.py`. It needs no API key.

To score the whole app on photos, run `python eval/score.py --photos image_corpus`. The photos are not in this repo because they are copyrighted.

## Data

- `data/iarc_full.csv` has 392 entries from IARC's published table (Volumes 1 to 123). `python build_kb.py` rebuilds it.
- `data/iarc_label_agents.csv` has 29 substances that can appear on labels, with synonyms, additive codes and a note on what the evidence covers. It includes newer decisions, such as talc moving to Group 2A in 2024.

## Limits

- IARC groups describe how strong the evidence is. They don't say how risky the amount in a product is.
- IARC decisions after Volume 123 are only included if they are in the smaller file.
- Contaminants and substances that form during cooking are rarely named on labels, so the app can't see them.
- It checks cancer hazards only, not allergens or irritants.

## Run it

```bash
git clone https://github.com/Akanshah520/VERIFY.git
cd VERIFY
python -m venv venv
venv\Scripts\activate          # macOS or Linux: source venv/bin/activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

The samples and pasted lists work without a key. To read photos, copy `.env.example` to `.env` and add a free [Groq](https://console.groq.com) key.

For the tests and the API:

```bash
pip install -r requirements-dev.txt
pytest
uvicorn app.main:app --reload   # then open http://127.0.0.1:8000/docs
```

## Disclaimer

This is not medical advice. Classifications come from the IARC Monographs.
