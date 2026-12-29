"""Write IARC's published table to data/iarc_full.csv. Run again to refresh it.

    pip install -r requirements-dev.txt
    python build_kb.py
"""
import csv
import io
import re

import pdfplumber
import requests

from app.agent.lookup import FULL_CSV, GROUP_MEANING

URL = "https://monographs.iarc.who.int/wp-content/uploads/2018/09/List_of_Classifications.pdf"
CAS = re.compile(r"^\d{2,7}-\d{2}-\d$")


def parse(pdf_bytes):
    rows = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            for row in page.extract_table() or []:
                if len(row) < 3:
                    continue
                cas, name, group = ((cell or "").strip() for cell in row[:3])
                if CAS.match(cas) and group in GROUP_MEANING:
                    name = " ".join(re.sub(r"<[^>]+>", "", name).split())
                    rows.append({"name": name, "cas_number": cas, "iarc_group": group})
    return rows


def main():
    response = requests.get(URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=60)
    response.raise_for_status()
    rows = parse(response.content)
    if len(rows) < 300:
        raise SystemExit(f"Only {len(rows)} rows parsed, expected about 390. The PDF layout may have changed.")
    with open(FULL_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, ["name", "cas_number", "iarc_group"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} entries to {FULL_CSV}")


if __name__ == "__main__":
    main()
