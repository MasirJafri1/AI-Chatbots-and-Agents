import streamlit as st
from langgraph_backend.chatbot import (
    chatbot,
    get_thread_title,
    retrieve_all_threads,
    save_thread_title,
)
from langgraph_backend.conversation_store import build_export
from langchain_core.messages import HumanMessage, AIMessage
import uuid


def gen_thread_id():
    return str(uuid.uuid4())


def reset_chat():
    thread_id = gen_thread_id()
    st.session_state["thread_id"] = thread_id
    add_thread(thread_id)
    st.session_state["message_history"] = []


def add_thread(thread_id):
    thread_id = str(thread_id)
    if thread_id not in st.session_state["chat_threads"]:
        st.session_state["chat_threads"].append(thread_id)


def load_convo(thread_id):
    state = chatbot.get_state(config={"configurable": {"thread_id": str(thread_id)}})
    return state.values.get("messages", [])


if "message_history" not in st.session_state:
    st.session_state["message_history"] = []
if "thread_id" not in st.session_state:
    st.session_state["thread_id"] = gen_thread_id()
if "chat_threads" not in st.session_state:
    st.session_state["chat_threads"] = retrieve_all_threads()

add_thread(st.session_state["thread_id"])
st.sidebar.title("LangGraph Chatbot")

if st.sidebar.button("New Chat"):
    reset_chat()

st.sidebar.header("My conversations")
for thread_id in st.session_state["chat_threads"]:
    title = get_thread_title(thread_id) or f"Conversation {str(thread_id)[:8]}"
    if st.sidebar.button(title, key=f"thread_{thread_id}"):
        st.session_state["thread_id"] = thread_id
        messages = load_convo(thread_id)
        st.session_state["message_history"] = [
            {
                "role": "user" if isinstance(message, HumanMessage) else "assistant",
                "content": message.content,
            }
            for message in messages
            if isinstance(message, (HumanMessage, AIMessage))
        ]

current_thread_id = str(st.session_state["thread_id"])
current_title = get_thread_title(current_thread_id) or ""
with st.sidebar.expander("Conversation settings", expanded=False):
    title_input = st.text_input(
        "Conversation name",
        value=current_title,
        max_chars=80,
        key=f"conversation_title_{current_thread_id}",
        placeholder=f"Conversation {current_thread_id[:8]}",
    )
    if st.button("Save name", key=f"save_conversation_title_{current_thread_id}"):
        try:
            save_thread_title(current_thread_id, title_input)
            st.success("Conversation name saved.")
            st.rerun()
        except ValueError as error:
            st.error(str(error))

for message in st.session_state["message_history"]:
    with st.chat_message(message["role"]):
        st.text(message["content"])

user_input = st.chat_input("type here")
if user_input:
    st.session_state["message_history"].append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.text(user_input)
    config = {
        "configurable": {"thread_id": current_thread_id},
        "metadata": {"thread_id": current_thread_id},
        "run_name": "chat_turn",
    }
    with st.chat_message("assistant"):
        def ai_only_stream():
            for message_chunk, metadata in chatbot.stream(
                {"messages": [HumanMessage(content=user_input)]},
                config=config,
                stream_mode="messages",
            ):
                if isinstance(message_chunk, AIMessage):
                    yield message_chunk.content

        ai_message = st.write_stream(ai_only_stream())
    st.session_state["message_history"].append(
        {"role": "assistant", "content": ai_message}
    )

# Read the checkpoint only after processing this run's prompt. This ensures
# the first turn and the most recent turn are included in both downloads.
current_messages = load_convo(current_thread_id)
if current_messages:
    display_title = get_thread_title(current_thread_id) or (
        f"Conversation {current_thread_id[:8]}"
    )
    markdown_data, markdown_filename, markdown_mime = build_export(
        current_thread_id, display_title, current_messages, "markdown"
    )
    json_data, json_filename, json_mime = build_export(
        current_thread_id, display_title, current_messages, "json"
    )
    with st.sidebar.expander("Export current conversation", expanded=False):
        st.download_button(
            "Download Markdown",
            data=markdown_data,
            file_name=markdown_filename,
            mime=markdown_mime,
            key=f"export_markdown_{current_thread_id}",
        )
        st.download_button(
            "Download JSON",
            data=json_data,
            file_name=json_filename,
            mime=json_mime,
            key=f"export_json_{current_thread_id}",
        )
