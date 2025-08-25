import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import streamlit as st
import pandas as pd
from dotenv import load_dotenv
from core.schema import TestcaseSchema
from core.orchestrator import Orchestrator
from core.exporter import Exporter

load_dotenv()

st.set_page_config(page_title="Unit Testcases Generator", layout="wide")

schema = TestcaseSchema.load_from_env()
exporter = Exporter(schema)

st.title("Unit Testcases — Generator (POC)")

with st.sidebar:
    st.subheader("Configuration")
    st.write("**Output columns (in order):**")
    st.code("\n".join(schema.columns))
    st.write(f"Excel sheet name: `{schema.sheet_name}`")

# Tabs matching your preferred layout
questions_tab, results_tab = st.tabs(["Questions", "Results"])

with questions_tab:
    st.markdown("### High-Level Question")
    st.write("Generate unit test cases from a Jira ticket and its linked docs.")

    st.markdown("### Sub-questions")
    st.markdown("- What fields can we deterministically extract from Jira and docs?\n- What columns should be included (project-specific)?\n- Are there regression/negative cases indicated by the ticket?")

    issue_key = st.text_input("Jira issue key", placeholder="PROJ-1234")
    run_btn = st.button("Generate testcases")

    if run_btn and issue_key:
        try:
            orch = Orchestrator(schema)
            result = orch.run(issue_key)
            st.session_state["rows"] = result["rows"]
            st.session_state["issue_key"] = issue_key
            st.session_state["context"] = result["context"]
            st.success("Generated. Switch to the Results tab.")
        except Exception as e:
            st.error(f"Generation failed: {e}")

with results_tab:
    st.markdown("### High-Level Question")
    st.write("Generate unit test cases for the selected Jira ticket.")

    st.markdown("### Insight to communicate")
    st.caption("AI extracted what it could from the ticket and documents. Please review and adjust if needed before download.")

    rows = st.session_state.get("rows")
    if rows:
        df = exporter.to_dataframe(rows)
        edited = st.data_editor(df, use_container_width=True, key="editor")
        st.download_button(
            "Download Excel (BCI Input File)",
            data=edited.to_excel(index=False, sheet_name=schema.sheet_name, engine="openpyxl"),
            file_name=f"{st.session_state.get('issue_key','testcases')}.xlsx",
        )
    else:
        st.info("No data yet. Run generation from the Questions tab.")