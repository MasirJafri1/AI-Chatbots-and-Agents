"""Flowchart Generator: turn a written process into Mermaid flowchart source.

Run it with ``streamlit run app.py`` after installing requirements.txt. The
generator itself (flowchart.py) is stdlib-only, so the tests run offline with no
Streamlit install and no model key.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

import flowchart


def run(description: str) -> str:
    """Generate diagram source for a description. Raises flowchart.DiagramError."""
    return flowchart.generate(description)


def model_client(prompt: str) -> str:
    """Optional model path. Only used when FLOWCHART_MODEL_KEY is set.

    Every way the call can fail - the endpoint is unreachable, it times out, it
    answers with an error status, or it returns something that is not the JSON
    object we expect - is turned into a DiagramError, so the page can show the
    reason and keep the diagram already on screen instead of stopping.
    """
    endpoint = os.environ.get("FLOWCHART_MODEL_URL", "")
    key = os.environ.get("FLOWCHART_MODEL_KEY", "")
    if not endpoint or not key:
        raise flowchart.DiagramError("Set FLOWCHART_MODEL_URL and FLOWCHART_MODEL_KEY first.")
    body = json.dumps({"prompt": prompt}).encode()
    try:
        # An invalid FLOWCHART_MODEL_URL raises here, so it is built inside the
        # guard with the call it belongs to.
        request = urllib.request.Request(
            endpoint,
            data=body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as error:
        raise flowchart.DiagramError(
            f"The model endpoint answered {error.code}. Try again, or switch the model off "
            "and use the offline generator."
        ) from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise flowchart.DiagramError(
            "Could not reach the model endpoint. Check FLOWCHART_MODEL_URL and the network, "
            "or switch the model off and use the offline generator."
        ) from error
    except ValueError as error:
        raise flowchart.DiagramError(
            "FLOWCHART_MODEL_URL is not a valid URL. Check it, or switch the model off "
            "and use the offline generator."
        ) from error

    try:
        payload = json.loads(raw)
    except ValueError as error:
        raise flowchart.DiagramError(
            "The model endpoint did not return JSON. Check FLOWCHART_MODEL_URL, or switch "
            "the model off and use the offline generator."
        ) from error
    if not isinstance(payload, dict):
        raise flowchart.DiagramError("The model endpoint returned JSON that is not an object.")
    text = payload.get("text", "")
    if not isinstance(text, str):
        raise flowchart.DiagramError("The model endpoint returned a 'text' field that is not a string.")
    return text


def run_with_model(description: str) -> str:
    """Generate through the model, validating whatever it returns."""
    return flowchart.generate_with_model(description, model_client)


def remember_source(state, source: str) -> None:
    """Point the generator and the editor at a freshly generated source.

    Streamlit rebuilds the page on every rerun and gives a text box a new
    identity when its default changes, which drops whatever was typed. Keeping
    both copies in session state means a new generation replaces the editor
    once, and later edits survive the reruns that follow.
    """
    state["source"] = source
    state["edited_source"] = source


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
            remember_source(st.session_state, source)

    if not st.session_state.get("source"):
        return

    st.subheader("Mermaid source")
    # A stable key keeps this box's identity across reruns, so an edit is not
    # thrown away by the next one.
    edited = st.text_area("Edit the diagram source", height=260, key="edited_source")
    ok, message = flowchart.validate_mermaid(edited)
    if not ok:
        st.error(message)
        return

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
