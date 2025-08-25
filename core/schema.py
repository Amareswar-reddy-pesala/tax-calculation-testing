from __future__ import annotations
from dataclasses import dataclass
from typing import List
import os

DEFAULT_COLUMNS = [
    "Transaction Type",
    "Message Type",
    "Company Code",
    "Division Code",
    "Document Number",
    "Line Item Number",
    "Extended Price",
    "Product Class Code",
    "flexibleCodeField2",
    "Document Date",
    "Destination Country",
    "Destination Main Division",
    "Phys Origin Country",
    "Phys Origin Main Division",
]

@dataclass
class TestcaseSchema:
    columns: List[str]
    sheet_name: str = os.getenv("OUTPUT_SHEET_NAME", "BCI Input File")

    @staticmethod
    def load_from_env() -> "TestcaseSchema":
        csv = os.getenv("TESTCASE_COLUMNS_CSV")
        if csv:
            cols = [c.strip() for c in csv.split(",") if c.strip()]
        else:
            cols = DEFAULT_COLUMNS
        return TestcaseSchema(columns=cols)