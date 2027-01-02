import pandas as pd
import streamlit as st

from redactor import (
    CATEGORY_LABELS,
    Detection,
    detect_pii,
    highlight_html,
    redact_text,
)

SAMPLE_TEXT = (
    "Contact Rahul at rahul@example.com or +1 (555) 234-5678 for project updates.\n"
    "Backup contact: Ms. Priya Sharma (priya.sharma@example.org).\n"
    "Server logs from 192.168.10.24 and 2001:0db8:85a3:0000:0000:8a2e:0370:7334.\n"
    "Reference IDs: SSN 123-45-6789, PAN ABCDE1234F."
)

st.set_page_config(page_title="PII Redaction Assistant", layout="wide")
st.title("AI Personal Information Redaction Assistant")

st.info(
    "All detection runs locally on your machine—unredacted text is never sent to external AI services. "
    "Automatic redaction may miss some sensitive information; always review detections before exporting."
)

if "input_text" not in st.session_state:
    st.session_state.input_text = ""

with st.sidebar:
    st.header("Redaction Categories")
    selected_categories = [
        cat
        for cat in CATEGORY_LABELS
        if st.checkbox(cat, value=True, key=f"cat_{cat}")
    ]
    if st.button("Load synthetic example"):
        st.session_state.input_text = SAMPLE_TEXT

uploaded = st.file_uploader(
    "Upload a plain-text file",
    type=["txt", "md", "csv", "log"],
)
if uploaded is not None:
    st.session_state.input_text = uploaded.getvalue().decode("utf-8", errors="replace")

source_text = st.text_area(
    "Input text",
    key="input_text",
    height=180,
    placeholder="Paste text here or upload a plain-text file...",
)

if not source_text:
    st.caption("Enter text or load the synthetic example from the sidebar to begin.")
    st.stop()

detections = detect_pii(source_text, selected_categories)

st.subheader("Detected Sensitive Information")
st.markdown(highlight_html(source_text, detections), unsafe_allow_html=True)

st.subheader("Review and Correct Detections")
if detections:
    rows = [
        {
            "Redact": d.enabled,
            "Category": d.category,
            "Detected Text": d.text,
            "Replacement": d.label,
            "Start": d.start,
            "End": d.end,
        }
        for d in detections
    ]
    edited_df = st.data_editor(
        pd.DataFrame(rows),
        use_container_width=True,
        hide_index=True,
        disabled=["Category", "Detected Text", "Start", "End"],
    )
    reviewed = [
        Detection(
            start=int(row["Start"]),
            end=int(row["End"]),
            text=str(row["Detected Text"]),
            category=str(row["Category"]),
            label=str(row["Replacement"]),
            source=detections[idx].source,
            enabled=bool(row["Redact"]),
        )
        for idx, row in edited_df.iterrows()
    ]
else:
    st.write("No sensitive information detected for the selected categories.")
    reviewed = []

redacted_output = redact_text(source_text, reviewed)

st.subheader("Redacted Output")
st.text_area("Preview", value=redacted_output, height=180, disabled=True)
st.download_button(
    label="Download redacted text",
    data=redacted_output,
    file_name="redacted.txt",
    mime="text/plain",
)
