# Unit Testcases POC — Streamlit + Agents

## Quick start
1. `python -m venv .venv && source .venv/bin/activate`
2. `pip install -r requirements.txt`
3. Copy `config/settings.example.env` to `.env` and fill values.
4. Ensure your Google Service Account has access to the docs/sheets you expect to parse.
5. Run: `streamlit run app/streamlit_app.py`

## Notes
- The schema of the output table is **dynamic**. Configure via `TESTCASE_COLUMNS_CSV` in `.env`. If not set, we use the sample you provided.
- Attachments supported (POC): PDF, DOCX, XLSX, CSV. Others are skipped with a note.
- Google Docs/Sheets: if tickets have links, we attempt to fetch content via Google APIs using your service account.
- This POC **does not** call Vertex. It focuses on **auto-generating test cases**.

## Add your own agents later
- Snowflake: create `core/snowflake_agent.py` implementing the same `BaseAgent` interface.
- Slack: create `core/slack_agent.py` to pull thread context.
