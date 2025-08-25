from __future__ import annotations
from dataclasses import dataclass
from typing import List
import re, os
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

SCOPES = [
    "https://www.googleapis.com/auth/documents.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]
TOKEN_PATH = "token.json"
GDRIVE_CREDENTIALS = "config/client_secrets.json"

@dataclass
class DocArtifact:
    doc_id: str
    title: str
    text: str

class GoogleDocsAgent:
    _creds = None
    _docs = None

    @classmethod
    def _get_docs_client(cls):
        if cls._docs is None:
            creds = None
            if os.path.exists(TOKEN_PATH):
                creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    flow = InstalledAppFlow.from_client_secrets_file(GDRIVE_CREDENTIALS, SCOPES)
                    creds = flow.run_local_server(port=0)
                with open(TOKEN_PATH, 'w') as token:
                    token.write(creds.to_json())
            cls._creds = creds
            cls._docs = build("docs", "v1", credentials=cls._creds)
        return cls._docs

    @staticmethod
    def extract_doc_ids(urls: List[str]) -> List[str]:
        ids = []
        for u in urls:
            m = re.search(r"/document/d/([a-zA-Z0-9_-]+)", u)
            if m:
                ids.append(m.group(1))
        return list(set(ids))

    def collect(self, urls: List[str]) -> List[DocArtifact]:
        doc_ids = self.extract_doc_ids(urls)
        arts: List[DocArtifact] = []
        docs_client = self._get_docs_client()
        for did in doc_ids:
            doc = docs_client.documents().get(documentId=did).execute()
            title = doc.get("title", "")
            content = doc.get("body", {}).get("content", [])
            texts = []
            for el in content:
                para = el.get("paragraph")
                if not para: continue
                for e in para.get("elements", []):
                    t = e.get("textRun", {}).get("content", "")
                    texts.append(t)
            arts.append(DocArtifact(did, title, "".join(texts)))
        return arts