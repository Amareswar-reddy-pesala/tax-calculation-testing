import os
import sys
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import argparse
import json
from dotenv import load_dotenv
from core.jira_agent import JiraAgent

load_dotenv()

parser = argparse.ArgumentParser(description="Smoke test Jira agent")
parser.add_argument("issue_key", help="Jira issue key, e.g. PROJ-1234")
args = parser.parse_args()

agent = JiraAgent()
artifact = agent.collect(args.issue_key)

# Print the collected artifact as JSON
print(json.dumps({
    "key": artifact.key,
    "summary": artifact.summary,
    "description": artifact.description,
    "comments": artifact.comments,
    "attachments": [
        {"filename": a.get("filename"), "mimeType": a.get("mimeType"), "error": a.get("error")} for a in artifact.attachments
    ],
    "links": artifact.links,
}, ensure_ascii=False, indent=2))
