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

st.title("Chat with the Reasearch Paper")
st.caption("This app allows you to chat with the arXiv research paper using the groq model")

assistant = Agent(
    model=Groq(id="openai/gpt-oss-120b", api_key=api_key),
    tools=[ArxivTools()],
)

query = st.text_input("Enter the Search Query", type="default")

if query:
    response = assistant.run(query, stream=False)
    st.write(response.content)