from __future__ import annotations
from dataclasses import dataclass
from typing import List, Dict, Any
import io
import pandas as pd
from pdfminer.high_level import extract_text
from pypdf import PdfReader
from docx import Document

@dataclass
class AttachmentArtifact:
    filename: str
    text: str
    tables: List[pd.DataFrame]

class AttachmentsAgent:
    def collect(self, attachments: List[Dict[str, Any]]) -> List[AttachmentArtifact]:
        arts: List[AttachmentArtifact] = []
        for a in attachments:
            filename = a.get("filename")
            content = a.get("content")
            if not content:
                arts.append(AttachmentArtifact(filename, text=a.get("error", ""), tables=[]))
                continue
            buf = io.BytesIO(content)
            text = ""
            tables: List[pd.DataFrame] = []
            if filename.lower().endswith(".pdf"):
                try:
                    text = extract_text(buf)
                except Exception:
                    try:
                        reader = PdfReader(buf)
                        text = "\n".join(page.extract_text() or "" for page in reader.pages)
                    except Exception as e:
                        text = f"<pdf parse error: {e}>"
            elif filename.lower().endswith(".docx"):
                try:
                    doc = Document(buf)
                    text = "\n".join(p.text for p in doc.paragraphs)
                except Exception as e:
                    text = f"<docx parse error: {e}>"
            elif filename.lower().endswith((".xlsx", ".xls")):
                try:
                    xls = pd.ExcelFile(buf)
                    for sn in xls.sheet_names:
                        df = xls.parse(sn)
                        tables.append(df)
                except Exception as e:
                    text = f"<excel parse error: {e}>"
            elif filename.lower().endswith(".csv"):
                try:
                    df = pd.read_csv(buf)
                    tables.append(df)
                except Exception as e:
                    text = f"<csv parse error: {e}>"
            else:
                text = "<unsupported attachment type>"
            arts.append(AttachmentArtifact(filename, text=text, tables=tables))
        return arts