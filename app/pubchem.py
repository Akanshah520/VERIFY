"""Ask PubChem, a free public chemistry database, for a chemical's CAS numbers."""
import time
from urllib.parse import quote

import httpx

URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/{name}/xrefs/RN/JSON"
TRY_AGAIN = {429, 500, 502, 503, 504}


class PubChemError(Exception):
    """PubChem could not give an answer."""


def fetch_cas_numbers(name, client=None, attempts=3, first_wait=1.0):
    """Return the CAS numbers PubChem lists for a name, or [] if it has none."""
    if client is None:
        with httpx.Client(timeout=10) as client:
            return fetch_cas_numbers(name, client, attempts, first_wait)

    url = URL.format(name=quote(name.strip(), safe=""))
    for attempt in range(attempts):
        if attempt:
            time.sleep(first_wait * 2 ** (attempt - 1))  # 1 s, then 2 s
        try:
            response = client.get(url)
        except httpx.TransportError:  # no internet, or too slow
            problem = "PubChem could not be reached"
            continue
        if response.status_code == 404:
            return []
        if response.status_code == 200:
            rows = response.json()["InformationList"]["Information"]
            return sorted({cas for row in rows for cas in row.get("RN", [])})
        problem = f"PubChem answered with error {response.status_code}"
        if response.status_code not in TRY_AGAIN:
            break
    raise PubChemError(problem)
