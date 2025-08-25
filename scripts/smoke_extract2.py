# scripts/smoke_extract.py
import os
import sys
import argparse
import json
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from dotenv import load_dotenv
from googleapiclient.errors import HttpError

from core.google_docs_agent import GoogleDocsAgent  # if present
from core.google_sheets_agent import GoogleSheetsAgent, SheetArtifact
from core.llm_client import ask_llm  # <-- reuse your function

load_dotenv()

parser = argparse.ArgumentParser(description="Smoke test Google Docs/Sheets agents")
sub = parser.add_subparsers(dest="cmd", required=True)

# --- doc subcommand ---
docp = sub.add_parser("doc", help="Extract a Google Doc")
docp.add_argument("url_or_id")
docp.add_argument("--out", type=str, default=None, help="Path to save JSON output (defaults to auto-named file)")
docp.add_argument(
    "--no-console",
    action="store_true",
    help="Do not print JSON to stdout (still writes to file)"
)

# --- sheet subcommand ---
shp = sub.add_parser("sheet", help="Extract a Google Sheet/Excel/CSV")
shp.add_argument("url_or_id")
shp.add_argument("--range", default="A1:Z1000")

# header options
shp.add_argument("--header-row", type=int, default=None, help="1-based header row for all tabs")
shp.add_argument("--header-rows", type=str, default=None, help='Per-tab rows, e.g. "Overview=5,Data=2"')
shp.add_argument("--auto-detect-header", action="store_true", help="Heuristic header detection (top N rows)")
shp.add_argument("--header-lookahead", type=int, default=10, help="Rows to consider in heuristic")

# LLM options
shp.add_argument("--use-llm-header", action="store_true", help="Use LLM to pick header row from top-k rows")
shp.add_argument("--llm-top-k-rows", type=int, default=10)
shp.add_argument("--llm-temperature", type=float, default=0.0)

# output options (sheet)
shp.add_argument("--out", type=str, default=None, help="Path to save JSON output (defaults to auto-named file)")
shp.add_argument(
    "--no-console",
    action="store_true",
    help="Do not print JSON to stdout (still writes to file)"
)

args = parser.parse_args()


def _parse_header_rows_map(s: str | None):
    if not s:
        return {}
    out = {}
    parts = [p.strip() for p in s.split(",") if p.strip()]
    for p in parts:
        if "=" not in p:
            continue
        name, val = p.split("=", 1)
        name = name.strip().strip('"').strip("'")
        try:
            out[name] = int(val.strip())
        except ValueError:
            pass
    return out


def _pack_sheet(o: SheetArtifact):
    sheets_obj = {}
    for name, df in o.sheets.items():
        sheets_obj[name] = {
            "columns": list(map(str, df.columns)),
            "rows": df.astype(str).to_dict(orient="records"),
        }
    return {"sheet_id": o.sheet_id, "title": o.title, "sheets": sheets_obj}


def _default_out_path(cmd: str) -> str:
    """Create a default filename in CWD like smoke_sheet_YYYYmmdd_HHMMSS.json"""
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"smoke_{cmd}_{ts}.json"
    return os.path.join(os.getcwd(), base)


def _write_json_file(path: str, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


try:
    if args.cmd == "doc":
        agent = GoogleDocsAgent()
        url = args.url_or_id
        if "/document/d/" not in url:
            url = f"https://docs.google.com/document/d/{url}/edit"

        out = agent.collect([url])
        result = [o.__dict__ for o in out]

    else:  # sheet
        agent = GoogleSheetsAgent()
        url = args.url_or_id
        if "/spreadsheets/d/" not in url:
            url = f"https://docs.google.com/spreadsheets/d/{url}/edit"

        header_rows_map = _parse_header_rows_map(args.header_rows)

        out = agent.collect(
            [url],
            range_a1=args.range,
            header_row=args.header_row,
            header_rows_by_sheet=header_rows_map,
            auto_detect_header=args.auto_detect_header,
            header_lookahead=args.header_lookahead,
            use_llm_header=args.use_llm_header,
            llm_top_k_rows=args.llm_top_k_rows,
            llm_temperature=args.llm_temperature,
            llm_fn=ask_llm if args.use_llm_header else None,  # pass your function
        )
        result = [_pack_sheet(o) for o in out]

    # --- always write to a file (default path if --out not provided) ---
    out_path = args.out or _default_out_path(args.cmd)
    _write_json_file(out_path, result)

    # --- optionally print to console (default: yes) ---
    if not getattr(args, "no_console", False):
        print(json.dumps(result, ensure_ascii=False, indent=2))

    print(f"\n✅ JSON output written to: {out_path}\n")

except HttpError as e:
    status = getattr(e, "resp", None).status if getattr(e, "resp", None) else None
    print(f"\nGoogle API error ({status or 'unknown'}): {e}\n")
    sys.exit(1)
except Exception as e:
    print(f"\nERROR: {e}\n")
    sys.exit(1)
