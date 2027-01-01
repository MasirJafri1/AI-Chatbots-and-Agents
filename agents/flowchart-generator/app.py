"""Flowchart Generator: turn a written process into Mermaid flowchart source.

Run it with ``streamlit run app.py`` after installing requirements.txt. The
generator itself (flowchart.py) is stdlib-only, so the tests run offline with no
Streamlit install and no model key.
"""

from __future__ import annotations

import os

import flowchart


def run(description: str) -> str:
    """Generate diagram source for a description. Raises flowchart.DiagramError."""
    return flowchart.generate(description)


def model_client(prompt: str) -> str:
    """Optional model path. Only used when FLOWCHART_MODEL_KEY is set."""
    import json
    import urllib.request

    endpoint = os.environ.get("FLOWCHART_MODEL_URL", "")
    key = os.environ.get("FLOWCHART_MODEL_KEY", "")
    if not endpoint or not key:
        raise flowchart.DiagramError("Set FLOWCHART_MODEL_URL and FLOWCHART_MODEL_KEY first.")
    body = json.dumps({"prompt": prompt}).encode()
    request = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        payload = json.loads(response.read().decode())
    return str(payload.get("text", ""))


def run_with_model(description: str) -> str:
    """Generate through the model, validating whatever it returns."""
    return flowchart.generate_with_model(description, model_client)


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="Flowchart Generator", page_icon="🔀")
    st.title("Flowchart Generator")
    st.write("Describe a process in plain words and get Mermaid flowchart source you can edit.")

    description = st.text_area(
        "Process description",
        value=(
            "A user enters login credentials. "
            "If the credentials are valid, redirect to the dashboard. "
            "Otherwise, display an error."
        ),
        height=140,
    )
    use_model = st.toggle("Use the configured model instead of the offline generator", value=False)

    if st.button("Generate", type="primary"):
        try:
            source = run_with_model(description) if use_model else run(description)
        except flowchart.DiagramError as error:
            st.error(str(error))
        else:
            st.session_state["source"] = source

    source = st.session_state.get("source")
    if not source:
        return

    st.subheader("Mermaid source")
    edited = st.text_area("Edit the diagram source", value=source, height=260)
    ok, message = flowchart.validate_mermaid(edited)
    if not ok:
        st.error(message)
        return

    st.session_state["source"] = edited
    st.download_button(
        "Download flowchart.mmd",
        data=flowchart.export_source(edited),
        file_name="flowchart.mmd",
        mime="text/plain",
    )

    st.subheader("Preview")
    st.components.v1.html(
        """
        <pre class="mermaid">%s</pre>
        <script type="module">
          import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.esm.min.mjs';
          mermaid.initialize({ startOnLoad: true, securityLevel: 'strict' });
        </script>
        """
        % edited.replace("&", "&amp;").replace("<", "&lt;"),
        height=420,
    )


if __name__ == "__main__":
    main()
