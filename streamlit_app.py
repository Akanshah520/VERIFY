import base64
import json
import os
import re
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

SAMPLES = json.loads((Path(__file__).parent / "data" / "samples.json").read_text(encoding="utf-8"))


def split_names(text):
    """One name per line, or a pasted list. Commas inside brackets stay together."""
    names = re.split(r"\n|,(?![^(\[]*[)\]])", text)
    return [n.strip(" .") for n in names if n.strip(" .")]


def load(names, product_type):
    st.session_state["names"] = "\n".join(names)
    st.session_state["product_type"] = product_type
    st.session_state["report"] = None


def clear_result():
    """An old result must not sit under edited ingredients."""
    st.session_state["report"] = None


st.title("🔎 VERIFY")
st.write("Check a food or cosmetic label against the IARC cancer-hazard list.")

st.session_state.setdefault("names", "")
st.session_state.setdefault("product_type", "edible")
st.session_state.setdefault("report", None)

st.subheader("1. Add a label")
sample_tab, photo_tab, paste_tab = st.tabs(["Try a sample", "Upload a photo", "Paste a list"])

with sample_tab:
    for column, sample in zip(st.columns(len(SAMPLES)), SAMPLES):
        if column.button(sample["title"], use_container_width=True):
            load(sample["ingredients"], sample["product_type"])

with photo_tab:
    photo = st.file_uploader("Photo of the ingredients list", type=["jpg", "jpeg", "png"])
    if photo and st.button("Read the label"):
        if not os.environ.get("GROQ_API_KEY"):
            st.error("Photo reading isn't set up here. Try a sample or paste a list.")
        else:
            with st.spinner("Reading the label..."):
                result = extract_ingredients({"image_b64": base64.b64encode(photo.getvalue()).decode()})
            if result.get("extraction_error"):
                st.warning(result["extraction_error"])
            else:
                load(result["raw_ingredients"], st.session_state["product_type"])

with paste_tab:
    st.write("Paste the ingredients into the box below, separated by commas or new lines.")

st.subheader("2. Check what was read")
st.text_area("Fix any mistakes before checking", key="names", height=220, on_change=clear_result)
st.radio("What is it?", ["edible", "topical"], key="product_type", horizontal=True,
         on_change=clear_result,
         format_func={"edible": "Food or drink", "topical": "Skin, hair or makeup"}.get)

if st.button("Check ingredients", type="primary"):
    names = split_names(st.session_state["names"])
    if names:
        st.session_state["report"] = agent.invoke(
            {"raw_ingredients": names, "product_type": st.session_state["product_type"]})["report"]
    else:
        st.session_state["report"] = None
        st.warning("Add at least one ingredient first.")

report = st.session_state["report"]
if report:
    st.subheader("3. Result")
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

st.divider()
st.caption("IARC groups say how strong the evidence is that something can cause cancer. "
           "They don't say how likely it is at the amount in a product. This is not medical advice.")
