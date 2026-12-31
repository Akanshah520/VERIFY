import hashlib
import json
import os
import re
import time
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="VERIFY", page_icon="🔎")

# On Streamlit Cloud the key lives in the app's secrets. Locally it is in .env.
try:
    if "GROQ_API_KEY" in st.secrets:
        os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]
except FileNotFoundError:
    pass

from app.agent.graph import agent  # noqa: E402
from app.agent.nodes import extract_ingredients  # noqa: E402
from app.agent.photo import is_small, prepare  # noqa: E402

SAMPLES = json.loads((Path(__file__).parent / "data" / "samples.json").read_text(encoding="utf-8"))
KIND_NAMES = {"edible": "Food or drink", "topical": "Skin, hair or makeup"}
TRIES = 3


@st.cache_resource
def photos_already_read():
    """Remember good reads, so the same photo never uses the free quota twice."""
    return {}


def split_names(text):
    """One name per line, or a pasted list. Commas inside brackets stay together."""
    names = re.split(r"\n|,(?![^(\[]*[)\]])", text)
    return [n.strip(" .") for n in names if n.strip(" .")]


def check(names, product_type, incomplete=False):
    """Check the names, and show them in the edit box in case one is wrong."""
    st.session_state["names"] = "\n".join(names)
    st.session_state["product_type"] = product_type
    st.session_state["report"] = agent.invoke(
        {"raw_ingredients": names, "product_type": product_type, "incomplete": incomplete})["report"]


def check_again():
    names = split_names(st.session_state["names"])
    if names:
        check(names, st.session_state["product_type"])


def read_photo(photo_bytes):
    """Read a label. When the free limit is hit, wait and try again."""
    known = photos_already_read()
    fingerprint = hashlib.sha256(photo_bytes).hexdigest()
    if fingerprint in known:
        return known[fingerprint]
    try:
        image_b64 = prepare(photo_bytes)
    except ValueError as error:
        return {"extraction_error": str(error)}

    note = st.empty()
    for attempt in range(TRIES):
        note.info("Reading the label...")
        result = extract_ingredients({"image_b64": image_b64})
        if result.get("error_kind") != "rate_limit" or attempt == TRIES - 1:
            break
        for left in range(round(result["retry_after"]), 0, -1):
            note.info(f"The free photo reader is busy. Trying again in {left} seconds...")
            time.sleep(1)
    note.empty()
    if not result.get("extraction_error"):
        known[fingerprint] = result
    return result


st.title("🔎 VERIFY")
st.write("Take a photo of a food or cosmetic label. See which ingredients are on the IARC cancer-hazard list.")

for key, value in {"names": "", "product_type": "edible", "report": None, "photo_done": None, "photo_error": None}.items():
    st.session_state.setdefault(key, value)

photo_tab, sample_tab, paste_tab = st.tabs(["Upload a photo", "Try a sample", "Paste a list"])

with photo_tab:
    photo = st.file_uploader("Photo of the ingredients list", type=["jpg", "jpeg", "png"])
    if photo is None:
        st.session_state["photo_done"] = st.session_state["photo_error"] = None
    else:
        retry = st.session_state["photo_error"] and st.button("Try this photo again")
        if retry or st.session_state["photo_done"] != photo.file_id:
            # Streamlit reruns this file on every click, so remember what was read.
            st.session_state["photo_done"] = photo.file_id
            st.session_state["report"] = None
            if os.environ.get("GROQ_API_KEY"):
                result = read_photo(photo.getvalue())
            else:
                result = {"extraction_error": "Photo reading isn't set up here. Try a sample or paste a list."}
            st.session_state["photo_error"] = result.get("extraction_error")
            if not st.session_state["photo_error"]:
                check(result["raw_ingredients"], result["product_type"], result["incomplete"])
            st.rerun()
        if not st.session_state["photo_error"] and is_small(photo.getvalue()):
            st.info("This photo is small, so some names may be misread. A closer photo works better.")
        if st.session_state["photo_error"]:
            st.warning(st.session_state["photo_error"])

with sample_tab:
    for column, sample in zip(st.columns(len(SAMPLES)), SAMPLES):
        column.button(sample["title"], use_container_width=True,
                      on_click=check, args=(sample["ingredients"], sample["product_type"]))

with paste_tab:
    pasted = st.text_area("Ingredients, separated by commas or new lines", height=150)
    kind = st.radio("What is it?", list(KIND_NAMES), format_func=KIND_NAMES.get, horizontal=True)
    if st.button("Check ingredients", type="primary"):
        if split_names(pasted):
            check(split_names(pasted), kind)
        else:
            st.warning("Paste at least one ingredient first.")

report = st.session_state["report"]
if report:
    st.subheader("Result")
    (st.warning if report["status"] == "flagged" else st.info)(report["summary"])

    for hit in report["flagged"]:
        entry = hit["match"]
        with st.container(border=True):
            st.markdown(f"**{hit['ingredient']}** · IARC Group {entry['iarc_group']}, {entry['meaning']}")
            if entry["context"]:
                st.write(entry["context"])
            details = [f"Listed as {entry['name']}"]
            if entry["cas_number"]:
                details.append(f"CAS {entry['cas_number']}")
            if entry["volume"]:
                details.append(f"IARC Volume {entry['volume']}")
            st.caption(" · ".join(details))

    for hint in report["possible"]:
        st.info(f"Did the label say **{hint['match']['name']}**? It was read as \"{hint['ingredient']}\".")

    if report["not_on_list"]:
        with st.expander(f"{len(report['not_on_list'])} names not on our list"):
            st.write(", ".join(report["not_on_list"]))
            st.caption("Not on the list means we found no entry. It does not mean safe.")

    with st.expander("Something misread? Fix it here"):
        st.text_area("Ingredients", key="names", height=220)
        st.radio("Product type", list(KIND_NAMES), key="product_type", format_func=KIND_NAMES.get, horizontal=True)
        st.button("Check again", on_click=check_again)

st.divider()
st.caption("IARC groups say how strong the evidence is that something can cause cancer. "
           "They don't say how likely it is at the amount in a product. This is not medical advice.")
