"""Streamlit entry point for the Knowledge Graph Builder."""
import json
from textwrap import fill

import networkx as nx
import streamlit as st
from streamlit_agraph import Config, Edge, Node, agraph

from extraction import MAX_TEXT, ExtractionError, build_graph, offline_extract, openai_extract

SAMPLE = (
    "Atlas was created by Nova Labs. Atlas uses Ember. "
    "Ember is a database written in Rust. Nova Labs supports Ember."
)


def reset_graph_selection():
    # A new component identity clears the previous click after a dropdown change.
    st.session_state.graph_version = st.session_state.get("graph_version", 0) + 1


def render_graph(graph):
    names = nx.get_node_attributes(graph, "label")
    # The component uses the title as a double-click URL. Keep its internal ID default.
    version = st.session_state.get("graph_version", 0)
    ids = {key: f"entity-{version}-{i}" for i, key in enumerate(graph)}
    nodes = [
        Node(id=ids[key], label=fill(names[key], 22), shape="box",
             color="#CCFBF1" if graph.out_degree(key) else "#DBEAFE",
             margin=12, font={"color": "#112D42", "size": 16})
        for key in graph
    ]
    edges = [
        Edge(source=ids[u], target=ids[v], label=fill(edge["label"], 20),
             color="#51718C", arrows="to", font={"background": "#FFFFFF", "size": 14})
        for u, v, edge in graph.edges(data=True)
    ]
    config = Config(height=440, directed=True, layout={"randomSeed": 42},
                    physics={"barnesHut": {"springLength": 190}, "stabilization": True})
    config.width = "100%"
    selected = agraph(nodes, edges, config)
    if selected in ids.values():
        st.session_state.entity = next(key for key in graph if ids[key] == selected)


def show_result(graph, skipped):
    if skipped:
        st.warning(f"Skipped {skipped} invalid or unsupported entries.")
    if not graph:
        st.info("No supported entities found. Try a shorter, explicit statement.")
        return

    st.divider()
    chart, inspector = st.columns([2, 1], gap="large")
    with chart:
        st.subheader("Relationship map")
        st.caption(f"{len(graph)} entities · {graph.number_of_edges()} relationships · "
                   "Click a node to inspect it or drag to rearrange.")
        render_graph(graph)
    with inspector:
        st.subheader("Evidence")
        names = nx.get_node_attributes(graph, "label")
        key = st.selectbox("Inspect entity", list(graph), format_func=names.get, key="entity",
                           on_change=reset_graph_selection)
        links = [(u, v, d) for u, v, d in graph.edges(data=True) if key in (u, v)]
        if not links:
            st.caption("No supported relationships for this entity.")
        for u, v, edge in links:
            with st.container(border=True):
                st.text(f"{names[u]} → {edge['label']} → {names[v]}")
                st.text(edge["evidence"])
        st.download_button(
            "Download graph JSON",
            json.dumps(nx.node_link_data(graph, edges="edges"), ensure_ascii=False, indent=2),
            file_name="knowledge-graph.json", mime="application/json",
        )


st.set_page_config(page_title="Knowledge Graph Builder", layout="wide")
st.title("Knowledge Graph Builder")
st.caption("Trace relationships back to the words that support them.")
mode = st.radio("Extraction method", ["Offline rules", "OpenAI"], horizontal=True)
if mode == "OpenAI":
    st.warning("Building sends this passage to OpenAI and may incur charges. Use non-sensitive text.")
else:
    st.caption("Try simple sentences using created, uses, supports, depends on or is a.")
text = st.text_area("Source text", SAMPLE, max_chars=MAX_TEXT, height=105)
if st.button("Build graph", type="primary"):
    reset_graph_selection()
    for field in ("result", "entity"):
        st.session_state.pop(field, None)
    try:
        with st.spinner("Extracting relationships…"):
            provider = offline_extract if mode == "Offline rules" else openai_extract
            graph, skipped = build_graph(text, provider)
            st.session_state.result = (text, mode, graph, skipped)
    except ExtractionError as error:
        st.error(str(error))

result = st.session_state.get("result")
if result and result[:2] == (text, mode):
    show_result(*result[2:])
