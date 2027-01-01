from search import get_research_result
import streamlit as st
from agno.agent import Agent
from agno.models.groq import Groq
from agno.tools.arxiv import ArxivTools
from dotenv import load_dotenv

from config import get_groq_api_key

load_dotenv()

try:
    api_key = get_groq_api_key()
except ValueError as e:
    st.error(str(e))
    st.stop()

st.title("Chat with the Research Paper")
st.caption("This app allows you to chat with arXiv research papers using the Groq model.")

assistant = Agent(
    model=Groq(id="openai/gpt-oss-120b", api_key=api_key),
    tools=[ArxivTools()],
)

if "research_result" not in st.session_state:
    st.session_state.research_result = None

with st.form("research_search_form"):
    query = st.text_input("Enter the Search Query", type="default")
    submitted = st.form_submit_button("Search")

if submitted and not query.strip():
    st.warning("Please enter a search query.")

elif submitted:
    with st.spinner("Researching papers..."):
        st.session_state.research_result = get_research_result(
            assistant,
            query,
            submitted,
            st.session_state.research_result,
        )

if st.session_state.research_result is not None:
    st.write(st.session_state.research_result)