import os
import re
import pandas as pd
import streamlit as st
from dotenv import load_dotenv
from langchain_community.utilities import SQLDatabase
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough

# Load environment variables if available
load_dotenv()

# Page configuration
st.set_page_config(
    page_title="Text-to-SQL RAG Chatbot",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS for styling
st.markdown("""
<style>
    .reportview-container {
        margin-top: -2em;
    }
    .badge {
        display: inline-block;
        padding: 0.25em 0.5em;
        font-size: 75%;
        font-weight: 700;
        line-height: 1;
        text-align: center;
        white-space: nowrap;
        vertical-align: baseline;
        border-radius: 0.25rem;
        background-color: #0366d6;
        color: white;
    }
</style>
""", unsafe_allow_html=True)

st.title("🗣️ Text-to-SQL Generative AI Chatbot")
st.caption("Talk to your relational database using Natural Language, powered by Google Gemini & LangChain.")

# Sidebar Configuration
with st.sidebar:
    st.header("⚙️ Configuration")
    
    api_key = st.text_input(
        "Google Gemini API Key",
        value=os.getenv("GOOGLE_API_KEY", ""),
        type="password",
        help="Enter your Google AI Studio Gemini API Key"
    )
    
    model_name = st.selectbox(
        "Gemini Model",
        options=["gemini-3.8-flash", "gemini-3.8-pro"],
        index=0
    )
    
    temperature = st.slider("Temperature", min_value=0.0, max_value=1.0, value=0.0, step=0.1)

    st.markdown("---")
    st.header("🗄️ Database Connection")
    db_mode = st.radio("Database Engine", options=["SQLite (Local Tutorial DB)", "MySQL Server"], index=0)

    if db_mode == "SQLite (Local Tutorial DB)":
        db_path = os.path.join(os.path.dirname(__file__), "regional_sales_data.db")
        if not os.path.exists(db_path):
            st.warning("regional_sales_data.db not found. Creating it from CSV files...")
            try:
                from setup_database import setup_sqlite
                setup_sqlite()
                st.success("Database created successfully!")
            except Exception as e:
                st.error(f"Error creating database: {e}")
        db_uri = f"sqlite:///{db_path}"
    else:
        mysql_host = st.text_input("Host", value=os.getenv("MYSQL_HOST", "localhost"))
        mysql_port = st.text_input("Port", value=os.getenv("MYSQL_PORT", "3306"))
        mysql_user = st.text_input("Username", value=os.getenv("MYSQL_USER", "root"))
        mysql_pass = st.text_input("Password", value=os.getenv("MYSQL_PASSWORD", ""), type="password")
        mysql_db = st.text_input("Database Name", value=os.getenv("MYSQL_DATABASE", "regional_sales_data"))
        import urllib.parse
        encoded_pass = urllib.parse.quote_plus(mysql_pass)
        db_uri = f"mysql+pymysql://{mysql_user}:{encoded_pass}@{mysql_host}:{mysql_port}/{mysql_db}"

    approach = st.selectbox(
        "Execution Mode",
        options=["LCEL Chain (Prompt to SQL)", "Agentic Approach (ReAct Agent)"],
        index=0,
        help="LCEL Chain translates to SQL directly. Agentic approach uses LangChain SQL toolkit to validate schemas and execute iteratively."
    )
    
    fast_mode = st.toggle(
        "⚡ Fast Mode (Instant SQL + Data)",
        value=True,
        help="Skips the secondary LLM summary to deliver SQL and database records in ~2 seconds."
    )

    st.markdown("---")
    st.header("💡 Sample Questions")
    sample_questions = [
        "What was the budget of Product 12?",
        "What are the names of all products in the products table?",
        "List all customer names from the customers table.",
        "Find the name and state of all regions in the regions table.",
        "What is the name of the customer with Customer Index = 1?",
        "What are the top 5 highest order quantities in sales_order?"
    ]
    selected_sample = st.selectbox("Click to populate question:", [""] + sample_questions)

# Initialize Database connection
@st.cache_resource
def get_database_connection(uri: str):
    if uri.startswith("sqlite"):
        return SQLDatabase.from_uri(
            uri,
            sample_rows_in_table_info=1,
            engine_args={"connect_args": {"check_same_thread": False}}
        )
    return SQLDatabase.from_uri(uri, sample_rows_in_table_info=1)

@st.cache_resource
def get_llm(model: str, key: str, temp: float):
    return ChatGoogleGenerativeAI(
        model=model,
        google_api_key=key,
        temperature=temp,
        max_retries=2,
        timeout=20
    )

@st.cache_data(show_spinner=False)
def get_cached_table_info(_database):
    return _database.get_table_info()

try:
    db = get_database_connection(db_uri)
    tables = db.get_usable_table_names()
    with st.sidebar:
        st.success(f"Connected! Tables: {', '.join(tables)}")
        with st.expander("🔍 View Table Schemas"):
            st.text(get_cached_table_info(db))
except Exception as e:
    st.error(f"Failed to connect to database: {e}")
    db = None

# Helper to clean up SQL markdown block
def extract_sql_query(raw_text: str) -> str:
    match = re.search(r"```(?:sql)?\s*(.*?)\s*```", raw_text, re.DOTALL | re.IGNORECASE)
    if match:
        return match.group(1).strip()
    clean = raw_text.strip()
    # Strip any leading 'sql' keyword
    if clean.lower().startswith("sql"):
        clean = clean[3:].strip()
    return clean

# Prompt Template matching the tutorial
TEMPLATE_SQL = """Based on the table schema below, write a SQL query that would answer the user's question:
Remember:
1. Only provide the SQL query, don't include anything else.
2. Provide the SQL query in a single line or standard SQL format.
3. Do not wrap with extra commentary or pleasantries.

Table Schema:
{schema}

Question: {question}
SQL Query:
"""

prompt_sql = ChatPromptTemplate.from_template(TEMPLATE_SQL)

TEMPLATE_RESPONSE = """Based on the user question, generated SQL query, and query results, answer the user question in clean, concise natural language.
If there are multiple rows, summarize the totals or key records clearly.

User Question: {question}
SQL Query: {query}
SQL Result: {result}

Answer:
"""
prompt_response = ChatPromptTemplate.from_template(TEMPLATE_RESPONSE)

# Session state for chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display previous messages
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if "sql" in msg:
            with st.expander("🛠️ Generated SQL Query"):
                st.code(msg["sql"], language="sql")
        if "data" in msg and msg["data"] is not None:
            with st.expander("📊 Database Records"):
                st.dataframe(msg["data"])

# Chat input
user_query = st.chat_input("Ask a question about the regional sales data...")
if selected_sample and st.session_state.get("last_selected_sample") != selected_sample:
    user_query = selected_sample
    st.session_state["last_selected_sample"] = selected_sample

if user_query:
    if not api_key:
        st.warning("⚠️ Please provide a Google Gemini API Key in the sidebar to proceed.")
        st.stop()

    if db is None:
        st.error("Database connection is not available.")
        st.stop()

    os.environ["GOOGLE_API_KEY"] = api_key

    # Display user question
    st.session_state.messages.append({"role": "user", "content": user_query})
    with st.chat_message("user"):
        st.markdown(user_query)

    with st.chat_message("assistant"):
        try:
            import time
            primary_llm = get_llm(model_name, api_key, temperature)
            backup_model = "gemini-3.8-pro" if model_name == "gemini-3.8-flash" else "gemini-3.8-flash"
            backup_llm = get_llm(backup_model, api_key, temperature)
            llm = primary_llm.with_fallbacks([backup_llm])

            if approach == "LCEL Chain (Prompt to SQL)":
                with st.spinner("Translating question to SQL..."):
                    schema = get_cached_table_info(db)
                    sql_chain = (
                        prompt_sql
                        | llm.bind(stop=["\nSQLResult:"])
                        | StrOutputParser()
                    )
                    
                    # Resilient retry for temporary 503 server demand spikes
                    clean_sql = None
                    last_invoke_err = None
                    for attempt in range(3):
                        try:
                            raw_sql = sql_chain.invoke({"schema": schema, "question": user_query})
                            clean_sql = extract_sql_query(raw_sql)
                            break
                        except Exception as invoke_err:
                            last_invoke_err = invoke_err
                            if "503" in str(invoke_err) or "high demand" in str(invoke_err).lower():
                                time.sleep(2 * (attempt + 1))
                            else:
                                raise invoke_err
                    
                    if not clean_sql:
                        raise last_invoke_err

                st.markdown("**🛠️ Generated SQL Query:**")
                st.code(clean_sql, language="sql")

                # Execute query and prepare preview
                df_preview = None
                db_result = ""
                try:
                    df_preview = pd.read_sql_query(clean_sql, db._engine)
                    total_rows = len(df_preview)
                    if total_rows > 10:
                        synth_result = f"Total records: {total_rows}. First 10 records:\n{df_preview.head(10).to_string(index=False)}"
                    else:
                        synth_result = df_preview.to_string(index=False)
                except Exception as sql_err:
                    try:
                        db_result = db.run(clean_sql)
                        synth_result = str(db_result)[:1000]
                    except Exception as e:
                        synth_result = f"Error executing SQL: {e}"

                # Display full tabular database records immediately
                if df_preview is not None and not df_preview.empty:
                    with st.expander(f"📊 Database Records ({len(df_preview)} rows)", expanded=True):
                        st.dataframe(df_preview)

                if fast_mode:
                    if df_preview is not None:
                        final_answer = f"Found **{len(df_preview)}** matching record(s) in the database."
                    else:
                        final_answer = f"Query executed: `{db_result}`"
                    st.markdown(f"💡 {final_answer}")
                else:
                    with st.spinner("Synthesizing explanation..."):
                        synthesizer_chain = prompt_response | llm | StrOutputParser()
                        final_answer = st.write_stream(
                            synthesizer_chain.stream({
                                "question": user_query,
                                "query": clean_sql,
                                "result": synth_result
                            })
                        )

                st.session_state.messages.append({
                    "role": "assistant",
                    "content": final_answer,
                    "sql": clean_sql,
                    "data": df_preview.head(50) if df_preview is not None else None
                })

            else:
                # Agentic Approach using LangChain SQL Toolkit
                from langchain_community.agent_toolkits.sql.base import create_sql_agent
                from langchain_community.agent_toolkits.sql.toolkit import SQLDatabaseToolkit

                toolkit = SQLDatabaseToolkit(db=db, llm=llm)
                agent_executor = create_sql_agent(
                    llm=llm,
                    toolkit=toolkit,
                    verbose=True,
                    handle_parsing_errors=True
                )
                agent_result = agent_executor.invoke({"input": user_query})
                agent_response = agent_result.get("output", "") if isinstance(agent_result, dict) else str(agent_result)
                st.markdown(agent_response)

                st.session_state.messages.append({
                    "role": "assistant",
                    "content": agent_response
                })

        except Exception as e:
            err_str = str(e)
            if "503" in err_str or "high demand" in err_str.lower():
                st.warning("⚠️ Google's Gemini servers are momentarily experiencing a high-traffic spike. Please retry your query in a few moments.")
            else:
                st.error(f"An error occurred: {e}")
