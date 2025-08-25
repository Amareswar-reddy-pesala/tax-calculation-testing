from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple
import re
import os
import io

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
TOKEN_PATH = "token.json"                  # delete if you change SCOPES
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
    dataframe: pd.DataFrame

# --------- ID utilities ---------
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

# --------- Range helpers (A1 -> 0-based row/col slices) ---------
_COL_RE = re.compile(r"^[A-Z]+$")
_A1_RE  = re.compile(r"^([A-Z]+)(\d+):([A-Z]+)(\d+)$", re.IGNORECASE)

def _col_letters_to_idx(col: str) -> int:
    """A->0, B->1, ..., Z->25, AA->26, etc."""
    col = col.upper()
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n - 1

def _parse_a1(a1: Optional[str]) -> Optional[Tuple[int,int,int,int]]:
    """
    Returns (r0, r1, c0, c1) 0-based, end-exclusive, or None if not parsable.
    Example: A1:Z100 -> (0, 100, 0, 26)
    """
    if not a1:
        return None
    m = _A1_RE.match(a1.strip())
    if not m:  # allow bare column-only like "A:Z" or row-only "1:100"
        # very light support for "A:Z"
        if ":" in a1 and all(p.strip() for p in a1.split(":")):
            left, right = a1.split(":", 1)
            if _COL_RE.match(left) and _COL_RE.match(right):
                return (0, None, _col_letters_to_idx(left), _col_letters_to_idx(right)+1)
        return None
    c1, r1, c2, r2 = m.groups()
    r0 = int(r1) - 1
    r1 = int(r2)     # end-exclusive
    c0 = _col_letters_to_idx(c1)
    c1_ = _col_letters_to_idx(c2) + 1
    return (r0, r1, c0, c1_)

def _crop_df_by_a1(df: pd.DataFrame, a1: Optional[str]) -> pd.DataFrame:
    idx = _parse_a1(a1)
    if not idx or df.empty:
        return df
    r0, r1, c0, c1 = idx
    # Convert to numpy-like slicing by position
    # Header is row 0 in our constructed DataFrame (we already used first row as header for Sheets;
    # for Excel/CSV we infer header from first row too).
    # Here we slice rows after header, so we offset by +0 because df already has proper header.
    r_end = r1 if r1 is not None else None
    return df.iloc[r0:r_end, c0:c1]

# --------- DataFrame helpers ---------
def _pad_rows(rows: List[List[str]], header_len: int) -> List[List[str]]:
    out = []
    for r in rows:
        if len(r) < header_len:
            out.append(r + [""] * (header_len - len(r)))
        else:
            out.append(r[:header_len])
    return out

# --------- Main Agent ---------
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
        """
        Resolve ID to (resolved_id, title, mimeType), following shortcuts.
        """
        meta = drive_client.files().get(
            fileId=fid,
            fields="id,name,mimeType,shortcutDetails(targetId,targetMimeType)",
            supportsAllDrives=True,
        ).execute()
        mime  = meta.get("mimeType")
        title = meta.get("name", fid)

        if mime == MIME_SHORTCUT:
            sc = meta.get("shortcutDetails", {}) or {}
            target_id   = sc.get("targetId")
            target_mime = sc.get("targetMimeType")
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
        """
        Download a non-Google-doc file (e.g., Excel/CSV) via Drive get_media.
        """
        buf = io.BytesIO()
        request = drive_client.files().get_media(fileId=fid)
        downloader = MediaIoBaseDownload(buf, request)
        done = False
        while not done:
            status, done = downloader.next_chunk()
            # you could print progress if needed: status.progress()
        return buf.getvalue()

    def _read_excel_or_csv(self, content: bytes, mime: str) -> pd.DataFrame:
        if mime in (MIME_XLSX, MIME_XLS):
            return pd.read_excel(io.BytesIO(content), engine="openpyxl")
        if mime == MIME_CSV:
            return pd.read_csv(io.BytesIO(content))
        if mime == MIME_TSV:
            return pd.read_csv(io.BytesIO(content), sep="\t")
        raise RuntimeError(f"Unsupported non-Google file mimeType={mime} for tabular read.")

    def collect(self, urls: List[str], range_a1: Optional[str] = None) -> List[SheetArtifact]:
        """
        For each input URL/ID:
          - If native Google Sheet: use Sheets API + first row as header
          - Else if Excel/CSV/TSV: download file bytes and read via pandas
          - Range (A1) is applied for both:
               * Google Sheet: via API
               * Excel/CSV: post-load crop
        """
        arts: List[SheetArtifact] = []
        sheets_client, drive_client = self._get_clients()

        for raw in self.extract_sheet_ids(urls):
            try:
                fid, title, mime = self._resolve_drive_file(drive_client, raw)
            except HttpError as e:
                status = getattr(e, "resp", None).status if getattr(e, "resp", None) else None
                if status == 404:
                    raise RuntimeError(
                        f"Drive 404 for fileId={raw}. Check the ID and access."
                    ) from e
                if status == 403:
                    raise RuntimeError(
                        f"Drive 403 for fileId={raw}. Share the file with the authenticated user."
                    ) from e
                raise

            # --------- Native Google Sheet path ---------
            if mime == MIME_SHEET:
                rng = range_a1 or "A1:Z1000"
                try:
                    resp = sheets_client.spreadsheets().values().get(
                        spreadsheetId=fid, range=rng
                    ).execute()
                except HttpError as e:
                    status = getattr(e, "resp", None).status if getattr(e, "resp", None) else None
                    if status == 400:
                        raise RuntimeError(
                            f"Sheets 400 for spreadsheetId={fid}, range='{rng}'. Check range formatting."
                        ) from e
                    if status == 403:
                        raise RuntimeError(
                            f"Sheets 403 for spreadsheetId={fid}. Share the file with the authenticated user."
                        ) from e
                    if status == 404:
                        raise RuntimeError(
                            f"Sheets 404 for spreadsheetId={fid}. Double-check the ID."
                        ) from e
                    raise

                values = resp.get("values", [])
                if not values:
                    df = pd.DataFrame()
                else:
                    header, rows = values[0], values[1:]
                    rows = _pad_rows(rows, len(header))
                    df = pd.DataFrame(rows, columns=header)

                arts.append(SheetArtifact(fid, title, df))
                continue

            # --------- Excel / CSV / TSV path ---------
            if mime in (MIME_XLSX, MIME_XLS, MIME_CSV, MIME_TSV):
                content = self._download_bytes(drive_client, fid)
                df = self._read_excel_or_csv(content, mime)

                # Optional: allow A1-style cropping post-load
                if range_a1:
                    df = _crop_df_by_a1(df, range_a1)

                arts.append(SheetArtifact(fid, title, df))
                continue

            # --------- Unsupported mime ---------
            raise RuntimeError(
                f"File {fid} ({title}) is mimeType={mime}, which isn't supported by this reader. "
                f"Supported: Google Sheets, Excel (.xls/.xlsx), CSV, TSV."
            )

        return arts
# End of google_sheets_agent.py