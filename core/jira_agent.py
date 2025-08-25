from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, Any, List
import os
from jira import JIRA

@dataclass
class JiraArtifact:
    key: str
    summary: str
    description: str
    comments: List[str]
    attachments: List[Dict[str, Any]]  # [{"filename":..., "mimeType":..., "content": bytes}]
    links: List[str]  # URLs from description/comments/attachments

class JiraAgent:
    def __init__(self):
        self.base_url = os.getenv("JIRA_BASE_URL")
        self.email = os.getenv("JIRA_EMAIL")
        self.token = os.getenv("JIRA_API_TOKEN")
        assert self.base_url and self.email and self.token, "Jira creds missing in .env"
        self.client = JIRA(server=self.base_url, basic_auth=(self.email, self.token))

    def collect(self, issue_key: str) -> JiraArtifact:
        issue = self.client.issue(issue_key, expand="renderedFields")
        summary = issue.fields.summary or ""
        desc = (issue.fields.description or "")
        # comments
        comments = []
        for c in self.client.comments(issue):
            comments.append(c.body or "")
        # attachments
        atts = []
        for a in issue.fields.attachment or []:
            try:
                # JIRA Python library exposes a .get() to stream content
                content = a.get()  # bytes
                atts.append({
                    "filename": a.filename,
                    "mimeType": getattr(a, "mimeType", None),
                    "content": content,
                })
            except Exception as e:
                atts.append({"filename": a.filename, "error": str(e)})
        # collect links from desc/comments (very simple)
        import re
        text_blobs = [desc] + comments
        link_pattern = re.compile(r"https?://\S+")
        links: List[str] = []
        for t in text_blobs:
            links.extend(link_pattern.findall(t or ""))
        return JiraArtifact(issue_key, summary, desc, comments, atts, list(set(links)))