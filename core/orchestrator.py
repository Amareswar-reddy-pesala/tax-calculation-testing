from __future__ import annotations
from typing import Dict, Any
from .schema import TestcaseSchema
from .jira_agent import JiraAgent
from .attachments_agent import AttachmentsAgent
from .google_docs_agent import GoogleDocsAgent
from .google_sheets_agent import GoogleSheetsAgent
from .context_builder import ContextBuilder
from .generator import TestcaseGenerator
from .validator import Validator
from .exporter import Exporter

class Orchestrator:
    def __init__(self, schema: TestcaseSchema):
        self.schema = schema
        self.jira = JiraAgent()
        self.atts = AttachmentsAgent()
        self.gdocs = GoogleDocsAgent()
        self.gsheets = GoogleSheetsAgent()
        self.generator = TestcaseGenerator(schema)
        self.validator = Validator(required=schema.columns)
        self.exporter = Exporter(schema)

    def run(self, issue_key: str) -> Dict[str, Any]:
        # Collect
        jart = self.jira.collect(issue_key)
        att_arts = self.atts.collect(jart.attachments)
        doc_arts = self.gdocs.collect(jart.links)
        sheet_arts = self.gsheets.collect(jart.links)
        # Build context
        ctx = ContextBuilder.build(jart, att_arts, doc_arts, sheet_arts)
        # Generate
        rows = self.generator.generate(ctx)
        rows = self.validator.validate(rows)
        return {
            "rows": rows,
            "context": ctx,
        }