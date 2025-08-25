from __future__ import annotations
from typing import List, Dict, Any
import datetime as dt

class Validator:
    def __init__(self, required: List[str]):
        self.required = required

    def _normalize_date(self, v: str) -> str:
        if not v:
            return v
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y", "%m/%d/%y"):
            try:
                return dt.datetime.strptime(v, fmt).strftime("%Y-%m-%d")
            except Exception:
                pass
        return v  # leave as-is if unknown

    def validate(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out = []
        for r in rows:
            for col in self.required:
                r[col] = r.get(col, "")
            # normalize dates for common column names
            for k in r.keys():
                if "date" in k.lower():
                    r[k] = self._normalize_date(str(r[k]))
            out.append(r)
        return out