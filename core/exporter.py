from __future__ import annotations
from typing import List, Dict, Any
import pandas as pd
from .schema import TestcaseSchema

class Exporter:
    def __init__(self, schema: TestcaseSchema):
        self.schema = schema

    def to_dataframe(self, rows: List[Dict[str, Any]]) -> pd.DataFrame:
        return pd.DataFrame(rows, columns=self.schema.columns)

    def to_excel(self, rows: List[Dict[str, Any]], path: str) -> str:
        df = self.to_dataframe(rows)
        with pd.ExcelWriter(path, engine="openpyxl") as xw:
            df.to_excel(xw, sheet_name=self.schema.sheet_name, index=False)
        return path