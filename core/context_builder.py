from __future__ import annotations
from dataclasses import dataclass
from typing import List
import pandas as pd

@dataclass
class UnifiedContext:
    title: str
    summary: str
    description: str
    comments_text: str
    attachments_text: str
    tables_preview: List[pd.DataFrame]
    gdocs_text: str
    gsheets_preview: List[pd.DataFrame]

class ContextBuilder:
    @staticmethod
    def build(jira_art, att_arts, doc_arts, sheet_arts) -> UnifiedContext:
        comments_text = "\n---\n".join(jira_art.comments)
        att_texts = []
        tables_preview = []
        for a in att_arts:
            if a.text:
                att_texts.append(f"## {a.filename}\n{a.text}")
            tables_preview.extend(a.tables[:2])  # limit preview for prompt size
        gdocs_text = "\n".join([f"## {d.title}\n{d.text}" for d in doc_arts])
        gsheets_preview = [s.dataframe.head(10) for s in sheet_arts if not s.dataframe.empty]
        return UnifiedContext(
            title=jira_art.key,
            summary=jira_art.summary,
            description=jira_art.description,
            comments_text=comments_text,
            attachments_text="\n\n".join(att_texts),
            tables_preview=tables_preview,
            gdocs_text=gdocs_text,
            gsheets_preview=gsheets_preview,
        )