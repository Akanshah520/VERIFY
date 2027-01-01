# VERIFY: ingredient hazard checker

**[Try the live app](https://verify-label-check.streamlit.app/)** (if it's asleep, click the wake-up button and give it a minute)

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

Both versions, scored on the same 13 label photos:

| | Precision | Recall |
|---|---|---|
| v1 | 0.83 | 0.56 |
| v2 | 1.00 | 0.78 |

v1 could read only 13 of the 20 test photos, because it hit a rate limit on the rest. v2 read 19, and found 10 of the 13 listed substances on them with no false alarms (recall 0.77).

Read these numbers with care:

- I improved v2 using these same photos, so a fair score needs new ones. That test is next.
- All 3 misses came from misreading the photo, not from matching. One of them is still a coal tar shampoo.
- On blurry labels the model sometimes repeats itself or makes up codes. The app rejects long runs of made-up codes and says when part of a label could not be read.
- This is a small test.

`python eval/score.py` compares v1 with the new matching step, and needs no API key. `python eval/score.py --photos image_corpus` scores the whole app. The photos are not in this repo because they are copyrighted.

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

## Use it from an AI app (MCP)

`mcp_server.py` lets AI apps such as Cursor check ingredients with VERIFY. It uses the same matching code as the live app, needs no API key and runs on your own computer.

![Cursor checking a shampoo with VERIFY](docs/mcp-cursor.png)

| Tool | What it does |
|---|---|
| `check_ingredients` | Checks one or more label names, synonyms or additive codes |
| `check_cas_number` | Looks up a chemical by its CAS number |
| `check_with_pubchem` | Looks up a chemical's other names on [PubChem](https://pubchem.ncbi.nlm.nih.gov), then checks their CAS numbers |

If PubChem doesn't answer, the tool tries three times and then reports an error. It never turns a failed lookup into "not listed".

PubChem can also return related chemicals, so its matches come with a note to check that it is the same substance.

To set it up, run `pip install -r requirements-mcp.txt`, then save this as `.cursor/mcp.json` with your own path:

```json
{
  "mcpServers": {
    "verify": {
      "type": "stdio",
      "command": "python",
      "args": ["C:/path/to/VERIFY/mcp_server.py"]
    }
  }
}
```

## Disclaimer

This is not medical advice. Classifications come from the IARC Monographs.
