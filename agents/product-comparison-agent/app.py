"""Streamlit UI: streamlit run app.py"""
import os

import streamlit as st
from dotenv import load_dotenv

from core import LABELS, PRIORITIES, compare, parse_text, table_rows, to_json, to_markdown
from extractor import extract

SAMPLE = "Processor: \nGPU: \nRAM: \nStorage: \nBattery: \nWeight: \nPrice: "


def main():
    load_dotenv()
    st.set_page_config(page_title="Product Comparison Agent", layout="wide")
    st.title("Product Specification Comparison Agent")
    use_llm = st.toggle("Use AI extraction for free-form text (needs GROQ_API_KEY)",
                        value=False, disabled=not os.getenv("GROQ_API_KEY"))
    count = st.number_input("Number of products", 2, 5, 2)
    inputs = []
    for i, column in enumerate(st.columns(int(count))):
        with column:
            name = st.text_input("Name", f"Product {i + 1}", key=f"name{i}")
            inputs.append((name.strip(), st.text_area("Specifications", SAMPLE, height=220, key=f"spec{i}")))
    priority = st.selectbox("Priority", list(PRIORITIES))
    with st.expander("Adjust importance (0 = ignore)"):
        weights = {f: st.slider(LABELS[f], 0, 5, PRIORITIES[priority].get(f, 0), key=f"{priority}-{f}")
                   for f in LABELS if f not in ("processor", "gpu")}
    if not st.button("Compare", type="primary"):
        return
    names = [n for n, _ in inputs]
    if not all(names) or len(set(names)) != len(names) or "Specification" in names:
        st.error("Give every product a unique name.")
        return
    products = {}
    for name, text in inputs:
        try:
            specs, warnings = extract(text) if use_llm else parse_text(text)
        except Exception as exc:  # provider and JSON errors are shown, not hidden
            st.error(f"Could not extract {name}: {exc}")
            return
        products[name] = specs
        for warning in warnings:
            st.warning(f"{name}: {warning}")
    result = compare(products, weights)
    st.table(table_rows(result))
    st.subheader(result["verdict"])
    for name in names:
        st.markdown(f"**{name}** {result['scores'].get(name, '')}")
        for label in ("advantages", "disadvantages"):
            for item in result[label][name]:
                st.text(f"{'+' if label == 'advantages' else '-'} {item}")
    for note in result["notes"]:
        st.caption(note)
    st.download_button("Download Markdown", to_markdown(result), "comparison.md", on_click="ignore")
    st.download_button("Download JSON", to_json(result), "comparison.json", on_click="ignore")


if __name__ == "__main__":
    main()
