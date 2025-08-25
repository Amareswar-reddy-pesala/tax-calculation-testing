# core/google_sheets_agent.py
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple, Dict, Callable
import re
import os
import io
import json

import pandas as pd

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseDownload
from google_auth_oauthlib.flow import InstalledAppFlow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]
TOKEN_PATH = "token.json"
GDRIVE_CREDENTIALS = "config/client_secrets.json"

# Drive mime types
MIME_SHEET    = "application/vnd.google-apps.spreadsheet"
MIME_SHORTCUT = "application/vnd.google-apps.shortcut"
MIME_XLSX     = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIME_XLS      = "application/vnd.ms-excel"
MIME_CSV      = "text/csv"
MIME_TSV      = "text/tab-separated-values"

@dataclass
class SheetArtifact:
    sheet_id: str
    title: str
    sheets: Dict[str, pd.DataFrame]  # tab name -> DataFrame

# ---------- ID utilities ----------
_URL_ID_RE = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})")

def _normalize_id_or_url(s: str) -> Optional[str]:
    if not s:
        return None
    s = s.strip()
    m = _URL_ID_RE.search(s)
    if m:
        return m.group(1)
    cand = s.split("?")[0].split("#")[0]
    return cand if re.fullmatch(r"[A-Za-z0-9_-]{20,}", cand) else None

# ---------- A1 helpers ----------
_COL_RE = re.compile(r"^[A-Z]+$")
_A1_RE  = re.compile(r"^([A-Z]+)(\d+):([A-Z]+)(\d+)$", re.IGNORECASE)

def _col_letters_to_idx(col: str) -> int:
    col = col.upper()
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n - 1

def _parse_a1(a1: Optional[str]):
    if not a1:
        return None
    m = _A1_RE.match(a1.strip())
    if not m:
        if ":" in a1 and all(p.strip() for p in a1.split(":")):
            left, right = a1.split(":", 1)
            if _COL_RE.match(left) and _COL_RE.match(right):
                return (0, None, _col_letters_to_idx(left), _col_letters_to_idx(right)+1)
        return None
    c1, r1, c2, r2 = m.groups()
    r0 = int(r1) - 1
    r1 = int(r2)
    c0 = _col_letters_to_idx(c1)
    c1_ = _col_letters_to_idx(c2) + 1
    return (r0, r1, c0, c1_)

def _crop_df_by_a1(df: pd.DataFrame, a1: Optional[str]) -> pd.DataFrame:
    idx = _parse_a1(a1)
    if not idx or df.empty:
        return df
    r0, r1, c0, c1 = idx
    r_end = r1 if r1 is not None else None
    return df.iloc[r0:r_end, c0:c1]

# ---------- Header helpers ----------
def _pad_rows(rows: List[List[str]], header_len: int) -> List[List[str]]:
    out = []
    for r in rows:
        if len(r) < header_len:
            out.append(r + [""] * (header_len - len(r)))
        else:
            out.append(r[:header_len])
    return out

def _is_numeric_like(x: str) -> bool:
    if x is None:
        return False
    s = str(x).strip().replace(",", "")
    if not s:
        return False
    try:
        float(s)
        return True
    except Exception:
        return False

def _score_candidate_header(row: List[str], next_rows: List[List[str]]) -> float:
    cells = [str(c).strip() for c in row if str(c).strip() != ""]
    if not cells:
        return -1.0
    total = len(cells)
    unique_ratio = len(set(cells)) / total if total else 0.0
    alpha_ratio  = sum(any(ch.isalpha() for ch in c) and not _is_numeric_like(c) for c in cells) / total
    numeric_ratio = sum(_is_numeric_like(c) for c in cells) / total

    below_numeric = None
    for r in next_rows:
        non_empty = [x for x in r if str(x).strip() != ""]
        if non_empty:
            below_numeric = sum(_is_numeric_like(x) for x in non_empty) / len(non_empty)
            break
    below_bonus = 0.25 * (below_numeric - numeric_ratio) if below_numeric is not None else 0.0

    return 2.0 * unique_ratio + 1.5 * alpha_ratio - 1.0 * numeric_ratio + below_bonus

def _detect_header_index(values: List[List[str]], lookahead: int = 10) -> int:
    n = min(lookahead, len(values))
    best_i, best_score = 0, -1e9
    for i in range(n):
        score = _score_candidate_header(values[i], values[i+1:i+4])
        if score > best_score:
            best_score, best_i = score, i
    return best_i

def _build_df_from_values(values: List[List[str]], header_row_idx: int) -> pd.DataFrame:
    if not values:
        return pd.DataFrame()
    header = [str(x) for x in (values[header_row_idx] if header_row_idx < len(values) else values[0])]
    data = values[header_row_idx + 1:] if header_row_idx + 1 < len(values) else []
    data = _pad_rows([[str(x) for x in r] for r in data], len(header))
    return pd.DataFrame(data, columns=header)

# ---------- Optional LLM integration ----------
def _truncate_cell(s: str, max_len: int = 60) -> str:
    s = "" if s is None else str(s)
    return (s[: max_len - 1] + "…") if len(s) > max_len else s

def _prepare_llm_rows(values: List[List[str]], top_k: int = 10, max_cols: int = 40, max_cell_len: int = 60):
    rows = values[:top_k]
    rows = [[_truncate_cell(c, max_cell_len) for c in r[:max_cols]] for r in rows]
    payload = {
        "instruction": (
            "Given the first K rows of a tabular dataset, choose which single row "
            "is the header row. Return JSON with fields: "
            '{"header_row_index": <0-based int>, "confidence": <0..1>, "reasons": "<short text>"}.\n'
            "Guidelines:\n"
            "- Header cells are short, non-numeric labels (unique-ish)\n"
            "- Rows below look more data-like\n"
            "- If unsure, pick the best candidate; do NOT return -1."
        ),
        "k": len(rows),
        "rows": [{"row_index": i, "cells": r} for i, r in enumerate(rows)],
    }
    return payload

def _json_from_text(txt: str) -> Optional[dict]:
    # Try direct JSON
    try:
        return json.loads(txt)
    except Exception:
        pass
    # Try substring between first { and last }
    if "{" in txt and "}" in txt:
        try:
            s = txt[txt.find("{"): txt.rfind("}")+1]
            return json.loads(s)
        except Exception:
            return None
    return None

def _llm_pick_header_row_with_fn(values: List[List[str]], llm_fn: Callable[..., str],
                                 top_k: int, temperature: float) -> Optional[int]:
    payload = _prepare_llm_rows(values, top_k=top_k)
    prompt = (
        "You are a careful data table analyst.\n"
        "Return ONLY a JSON object with fields: "
        '{"header_row_index": <int>, "confidence": <0..1>, "reasons": "<short text>"}.\n\n'
        f"DATA:\n{json.dumps(payload, ensure_ascii=False)}"
    )
    try:
        txt = llm_fn(
            prompt=prompt,
            system="You are a careful data table analyst. Output only valid JSON.",
            max_tokens=400,
            temperature=temperature,
            response_format={"type": "json_object"},
        )
    except TypeError:
        # If caller's ask_llm doesn't accept response_format, call without it
        txt = llm_fn(
            prompt=prompt,
            system="You are a careful data table analyst. Output only valid JSON.",
            max_tokens=400,
            temperature=temperature,
        )
    except Exception:
        return None

    obj = _json_from_text(txt or "")
    if not obj:
        return None
    try:
        idx = int(obj.get("header_row_index"))
        return idx if idx >= 0 else None
    except Exception:
        return None

# ---------- Main Agent ----------
class GoogleSheetsAgent:
    _creds = None
    _sheets = None
    _drive = None

    @classmethod
    def _get_clients(cls):
        if cls._sheets is None or cls._drive is None:
            creds = None
            if os.path.exists(TOKEN_PATH):
                creds = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    creds.refresh(Request())
                else:
                    flow = InstalledAppFlow.from_client_secrets_file(GDRIVE_CREDENTIALS, SCOPES)
                    creds = flow.run_local_server(port=0)
                with open(TOKEN_PATH, "w") as token:
                    token.write(creds.to_json())
            cls._creds = creds
            cls._sheets = build("sheets", "v4", credentials=creds)
            cls._drive  = build("drive",  "v3", credentials=creds)
        return cls._sheets, cls._drive

    @staticmethod
    def extract_sheet_ids(urls: List[str]) -> List[str]:
        seen = set()
        out: List[str] = []
        for u in urls:
            sid = _normalize_id_or_url(u)
            if sid and sid not in seen:
                seen.add(sid)
                out.append(sid)
        return out

    def _resolve_drive_file(self, drive_client, fid: str) -> Tuple[str, str, str]:
        meta = drive_client.files().get(
            fileId=fid,
            fields="id,name,mimeType,shortcutDetails(targetId,targetMimeType)",
            supportsAllDrives=True,
        ).execute()
        mime  = meta.get("mimeType")
        title = meta.get("name", fid)

        if mime == MIME_SHORTCUT:
            sc = meta.get("shortcutDetails", {}) or {}
            target_id = sc.get("targetId")
            if not target_id:
                raise RuntimeError(f"Drive shortcut {fid} has no targetId.")
            tmeta = drive_client.files().get(
                fileId=target_id,
                fields="id,name,mimeType",
                supportsAllDrives=True,
            ).execute()
            return tmeta["id"], tmeta.get("name", title), tmeta.get("mimeType")

        return fid, title, mime

    def _download_bytes(self, drive_client, fid: str) -> bytes:
        buf = io.BytesIO()
        request = drive_client.files().get_media(fileId=fid)
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()
        return buf.getvalue()

    def _read_excel_or_csv_all(self, content: bytes, mime: str) -> Dict[str, pd.DataFrame]:
        if mime in (MIME_XLSX, MIME_XLS):
            return pd.read_excel(io.BytesIO(content), sheet_name=None, header=None, engine="openpyxl")
        if mime == MIME_CSV:
            return {"Sheet1": pd.read_csv(io.BytesIO(content), header=None)}
        if mime == MIME_TSV:
            return {"Sheet1": pd.read_csv(io.BytesIO(content), sep="\t", header=None)}
        raise RuntimeError(f"Unsupported mimeType={mime} for tabular read.")

    def _values_for_all_tabs(self, sheets_client, spreadsheet_id: str, rng: Optional[str]) -> Dict[str, List[List[str]]]:
        meta = sheets_client.spreadsheets().get(
            spreadsheetId=spreadsheet_id,
            fields="sheets(properties(title))"
        ).execute()
        titles = [s["properties"]["title"] for s in meta.get("sheets", [])]
        if not titles:
            return {}
        a1 = rng or "A1:Z1000"
        ranges = [f"'{t}'!{a1}" for t in titles]
        resp = sheets_client.spreadsheets().values().batchGet(
            spreadsheetId=spreadsheet_id, ranges=ranges
        ).execute()
        return {t: vr.get("values", []) or [] for t, vr in zip(titles, resp.get("valueRanges", []))}

    def collect(
        self,
        urls: List[str],
        range_a1: Optional[str] = None,
        header_row: Optional[int] = None,                       # 1-based global
        header_rows_by_sheet: Optional[Dict[str, int]] = None,  # per-sheet 1-based
        auto_detect_header: bool = False,                       # heuristic
        header_lookahead: int = 10,
        use_llm_header: bool = False,                           # NEW: enable LLM selection
        llm_top_k_rows: int = 10,                               # rows to show LLM
        llm_temperature: float = 0.0,                           # creativity
        llm_fn: Optional[Callable[..., str]] = None,            # your ask_llm function
    ) -> List[SheetArtifact]:
        """
        Header precedence per tab:
          1) header_rows_by_sheet[tab] (1-based)
          2) header_row (1-based global)
          3) LLM (if use_llm_header and llm_fn provided)
          4) heuristic auto-detect (if enabled)
          5) first row
        """
        header_rows_by_sheet = header_rows_by_sheet or {}
        arts: List[SheetArtifact] = []
        sheets_client, drive_client = self._get_clients()

        for raw in self.extract_sheet_ids(urls):
            try:
                fid, title, mime = self._resolve_drive_file(drive_client, raw)
            except HttpError as e:
                status = getattr(e, "resp", None).status if getattr(e, "resp", None) else None
                if status == 404:
                    raise RuntimeError(f"Drive 404 for fileId={raw}. Check the ID and access.") from e
                if status == 403:
                    raise RuntimeError(f"Drive 403 for fileId={raw}. Share the file with the authenticated user.") from e
                raise

            # ---- Native Google Sheet: all tabs ----
            if mime == MIME_SHEET:
                values_by_tab = self._values_for_all_tabs(sheets_client, fid, range_a1)
                df_map: Dict[str, pd.DataFrame] = {}
                for tab, values in values_by_tab.items():
                    # decide header row
                    if tab in header_rows_by_sheet:
                        hidx = max(0, header_rows_by_sheet[tab] - 1)
                    elif header_row is not None:
                        hidx = max(0, header_row - 1)
                    elif use_llm_header and llm_fn:
                        cand = _llm_pick_header_row_with_fn(values, llm_fn, top_k=llm_top_k_rows, temperature=llm_temperature)
                        hidx = cand if cand is not None else (
                            _detect_header_index(values, lookahead=header_lookahead) if auto_detect_header else 0
                        )
                    elif auto_detect_header:
                        hidx = _detect_header_index(values, lookahead=header_lookahead)
                    else:
                        hidx = 0
                    df_map[tab] = _build_df_from_values(values, hidx)
                arts.append(SheetArtifact(fid, title, df_map))
                continue

            # ---- Excel/CSV/TSV ----
            if mime in (MIME_XLSX, MIME_XLS, MIME_CSV, MIME_TSV):
                content = self._download_bytes(drive_client, fid)
                raw_map = self._read_excel_or_csv_all(content, mime)  # header=None
                df_map: Dict[str, pd.DataFrame] = {}

                for tab, raw_df in raw_map.items():
                    df_pos = _crop_df_by_a1(raw_df, range_a1) if range_a1 else raw_df
                    values = df_pos.astype(str).where(pd.notna(df_pos), "").values.tolist()

                    if tab in header_rows_by_sheet:
                        hidx = max(0, header_rows_by_sheet[tab] - 1)
                    elif header_row is not None:
                        hidx = max(0, header_row - 1)
                    elif use_llm_header and llm_fn:
                        cand = _llm_pick_header_row_with_fn(values, llm_fn, top_k=llm_top_k_rows, temperature=llm_temperature)
                        hidx = cand if cand is not None else (
                            _detect_header_index(values, lookahead=header_lookahead) if auto_detect_header else 0
                        )
                    elif auto_detect_header:
                        hidx = _detect_header_index(values, lookahead=header_lookahead)
                    else:
                        hidx = 0

                    df_map[tab] = _build_df_from_values(values, hidx)

                if mime in (MIME_CSV, MIME_TSV) and len(df_map) == 1:
                    only_key = next(iter(df_map))
                    if only_key != title:
                        df_map = {title: df_map[only_key]}

                arts.append(SheetArtifact(fid, title, df_map))
                continue

            # ---- Unsupported ----
            raise RuntimeError(
                f"File {fid} ({title}) is mimeType={mime}, which isn't supported. "
                f"Supported: Google Sheets, Excel (.xls/.xlsx), CSV, TSV."
            )
        return arts
# ---------- End of file ----------