from __future__ import annotations
from typing import List, Dict, Any
import os, json
from openai import OpenAI
from .schema import TestcaseSchema
from .llm_client import ask_llm

class TestcaseGenerator:
    def __init__(self, schema: TestcaseSchema):
        self.schema = schema
        self.client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        self.model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.temperature = float(os.getenv("OPENAI_TEMPERATURE", "0.1"))

    def _make_prompt(self, ctx, extra_instructions: str = "") -> str:
        cols = ", ".join(self.schema.columns)
        tables_desc = "\n\n".join([t.head(5).to_markdown(index=False) for t in ctx.tables_preview]) if ctx.tables_preview else ""
        sheets_desc = "\n\n".join([df.head(5).to_markdown(index=False) for df in ctx.gsheets_preview]) if ctx.gsheets_preview else ""
        with open("prompts/unit_test_cases.md", "r", encoding="utf-8") as f:
            base = f.read()
        return f"""
                {base}

                HEADERS (in order): {cols}

                JIRA SUMMARY:\n{ctx.summary}

                JIRA DESCRIPTION:\n{ctx.description}

                JIRA COMMENTS:\n{ctx.comments_text}

                ATTACHMENTS (text):\n{ctx.attachments_text}

                ATTACHMENTS/GSHEETS (tables preview):\n{tables_desc}\n{sheets_desc}

                {extra_instructions}
                        """.strip()

    def generate(self, ctx) -> List[Dict[str, Any]]:
        prompt = self._make_prompt(ctx)
        system = "You return strict JSON only."
        resp = ask_llm(prompt, system=system, response_format={"type": "json_object"})
        data = json.loads(resp)
        rows = data.get("rows", [])
        # Ensure only the configured columns and order
        normalized = []
        for r in rows:
            normalized.append({c: r.get(c, "") for c in self.schema.columns})
        return normalized