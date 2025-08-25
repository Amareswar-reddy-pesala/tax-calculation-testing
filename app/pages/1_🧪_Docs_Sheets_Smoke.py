import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))
import json
import streamlit as st
import pandas as pd
from dotenv import load_dotenv

# Reuse the agents from core
from core.google_docs_agent import GoogleDocsAgent
from core.google_sheets_agent import GoogleSheetsAgent

load_dotenv()

st.set_page_config(page_title="Docs/Sheets Smoke Tests", layout="wide")
st.title("🧪 Google Docs & Sheets — Smoke Tests")

st.caption("Paste a Google Doc or Sheet URL/ID and extract text/tables. No Jira needed.")

with st.sidebar:
    st.subheader("Config")
    creds = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    st.write("Service Account:")
    st.code(creds or "<not set>")
    st.caption("Make sure the service account email has access to the target doc/sheet.")

mode = st.radio("Choose what to test:", ["Google Docs", "Google Sheets"], horizontal=True)

if mode == "Google Docs":
    url_or_id = st.text_input("Google Doc URL or ID")
    go = st.button("Extract Doc Text")
    if go and url_or_id:
        try:
            agent = GoogleDocsAgent()
            # Accept either ID or URL
            if "/document/d/" in url_or_id:
                urls = [url_or_id]
            else:
                urls = [f"https://docs.google.com/document/d/{url_or_id}/edit"]
            docs = agent.collect(urls)
            if not docs:
                st.warning("No document content found or access denied.")
            for d in docs:
                st.subheader(d.title or d.doc_id)
                st.text_area("Extracted Text", d.text, height=400)
                payload = {"doc_id": d.doc_id, "title": d.title, "text": d.text}
                st.download_button("Download JSON", data=json.dumps(payload, ensure_ascii=False, indent=2), file_name=f"{d.doc_id}.json")
        except Exception as e:
            st.error(f"Docs extraction failed: {e}")

else:  # Google Sheets
    url_or_id = st.text_input("Google Sheet URL or ID")
    range_a1 = st.text_input("Range (A1 notation)", value="A1:Z1000")
    go = st.button("Extract Sheet Values")
    if go and url_or_id:
        try:
            agent = GoogleSheetsAgent()
            # Accept either ID or URL
            if "/spreadsheets/d/" in url_or_id:
                urls = [url_or_id]
            else:
                urls = [f"https://docs.google.com/spreadsheets/d/{url_or_id}/edit"]
            sheets = agent.collect(urls, range_a1=range_a1 or None)
            if not sheets:
                st.warning("No sheet content found or access denied.")
            for s in sheets:
                st.subheader(s.title or s.sheet_id)
                if s.dataframe.empty:
                    st.info("No rows returned for the specified range.")
                else:
                    st.dataframe(s.dataframe.head(100), use_container_width=True)
                # Offer CSV/JSON downloads
                csv = s.dataframe.to_csv(index=False)
                st.download_button("Download CSV", data=csv, file_name=f"{s.title or s.sheet_id}.csv")
                payload = {
                    "sheet_id": s.sheet_id,
                    "title": s.title,
                    "columns": list(map(str, s.dataframe.columns)),
                    "rows": s.dataframe.astype(str).to_dict(orient="records"),
                }
                st.download_button("Download JSON", data=json.dumps(payload, ensure_ascii=False, indent=2), file_name=f"{s.title or s.sheet_id}.json")
        except Exception as e:
            st.error(f"Sheets extraction failed: {e}")