import os
import pytest

GOOGLE_CREDS = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")

@pytest.mark.skipif(not GOOGLE_CREDS, reason="No Google creds in env")
def test_docs_agent_imports():
    from core.google_docs_agent import GoogleDocsAgent
    assert GoogleDocsAgent is not None

@pytest.mark.skipif(not GOOGLE_CREDS, reason="No Google creds in env")
def test_sheets_agent_imports():
    from core.google_sheets_agent import GoogleSheetsAgent
    assert GoogleSheetsAgent is not None