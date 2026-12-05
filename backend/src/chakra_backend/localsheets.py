"""Local .xlsx workbooks behind the SheetsClient protocol, and a router that picks Google or local by spreadsheet id.

A local spreadsheet id is `local:<path relative to the studio root>`. Every cell is written as text, so values that start
with `=`, `+`, `-` or `@` are never evaluated. A save goes to a temporary file that then replaces the workbook, so a crash or a
workbook held open in Excel leaves the old file intact (reported as `sheets_unavailable`).
"""
from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from openpyxl import Workbook, load_workbook

from .errors import ChakraError

PREFIX = "local:"
LIMIT = 30000  # Excel allows 32,767 characters in a cell; keep clear of it


def is_local(spreadsheet_id: str) -> bool:
    return spreadsheet_id.startswith(PREFIX)


class LocalSheets:
    def __init__(self, root: Path | Callable[[], Path]) -> None:
        self._root = root  # a folder, or a function returning it (the studio folder follows the app registry's data root)

    @property
    def root(self) -> Path:
        return Path(self._root() if callable(self._root) else self._root)

    def path(self, spreadsheet_id: str) -> Path:
        rel = spreadsheet_id[len(PREFIX):] if is_local(spreadsheet_id) else ""
        p = PurePosixPath(rel.replace("\\", "/"))
        if not rel or p.is_absolute() or ".." in p.parts or ":" in rel:
            raise ChakraError("validation_failed", f"invalid local spreadsheet id '{spreadsheet_id}'")
        return self.root.joinpath(*p.parts)

    # ---- file access
    def _open(self, sid: str, create: bool = False) -> Workbook:
        path = self.path(sid)
        if not path.exists():
            if not create:
                raise ChakraError("sheets_unavailable", f"{path.name} does not exist")
            wb = Workbook()
            wb.remove(wb["Sheet"])
            return wb
        try:
            return load_workbook(path)
        except Exception as e:  # corrupt or unreadable: never overwrite it
            raise ChakraError("sheets_unavailable", f"cannot read {path.name}: {type(e).__name__}") from e

    def _save(self, sid: str, wb: Workbook) -> None:
        path = self.path(sid)
        tmp = path.with_name(path.name + ".tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            wb.save(tmp)
            os.replace(tmp, path)
        except OSError as e:  # locked by Excel, read only, disk full
            raise ChakraError("sheets_unavailable", f"cannot write {path.name} (is it open in Excel?): {type(e).__name__}") from e
        finally:
            tmp.unlink(missing_ok=True)

    @staticmethod
    def _sheet(wb: Workbook, tab: str):
        if tab not in wb.sheetnames:
            raise ChakraError("sheets_unavailable", f"tab '{tab}' not found")
        return wb[tab]

    @staticmethod
    def _put(ws, row: int, values: list[str]) -> None:
        header = [c.value for c in ws[1]] if ws.max_row >= 1 else []
        for col, v in enumerate(values, start=1):
            text = "" if v is None else str(v)
            if len(text) > LIMIT:
                name = header[col - 1] if col <= len(header) and header[col - 1] else f"column {col}"
                raise ChakraError("validation_failed", f"field '{name}' of '{ws.title}' is longer than {LIMIT} characters")
            cell = ws.cell(row=row, column=col)
            cell.value = text
            cell.data_type = "s"  # text, even when it looks like a formula

    # ---- SheetsClient
    def read(self, spreadsheet_id: str, tab: str) -> list[list[str]]:
        ws = self._sheet(self._open(spreadsheet_id), tab)
        rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
        while rows and not any(rows[-1]):
            rows.pop()
        return rows

    def update_rows(self, spreadsheet_id: str, tab: str, rows: dict[int, list[str]]) -> None:
        if not rows:
            return
        wb = self._open(spreadsheet_id)
        ws = self._sheet(wb, tab)
        for i, values in rows.items():
            self._put(ws, i + 1, values)
        self._save(spreadsheet_id, wb)

    def append_rows(self, spreadsheet_id: str, tab: str, rows: list[list[str]]) -> None:
        if not rows:
            return
        wb = self._open(spreadsheet_id)
        ws = self._sheet(wb, tab)
        for values in rows:
            self._put(ws, ws.max_row + 1, values)
        self._save(spreadsheet_id, wb)

    def delete_rows(self, spreadsheet_id: str, tab: str, indexes: list[int]) -> None:
        if not indexes:
            return
        wb = self._open(spreadsheet_id)
        ws = self._sheet(wb, tab)
        for i in sorted(indexes, reverse=True):  # bottom-up keeps the other indexes valid
            ws.delete_rows(i + 1)
        self._save(spreadsheet_id, wb)

    def ensure_tab(self, spreadsheet_id: str, tab: str, header: list[str]) -> bool:
        wb = self._open(spreadsheet_id, create=True)
        if tab in wb.sheetnames:
            ws = wb[tab]
            have = [str(c.value or "") for c in ws[1]] if ws.max_row >= 1 and ws.max_column >= 1 else []
            seen = {h.strip().lower() for h in have if h}
            extra = [h for h in header if h.lower() not in seen]
            if extra:
                for j, h in enumerate(extra, start=len(have) + 1):
                    cell = ws.cell(row=1, column=j)
                    cell.value = h
                    cell.data_type = "s"
                self._save(spreadsheet_id, wb)
            return False
        ws = wb.create_sheet(tab)
        self._put(ws, 1, header)
        self._save(spreadsheet_id, wb)
        return True

    def tab_names(self, spreadsheet_id: str) -> list[str]:
        return list(self._open(spreadsheet_id).sheetnames)

    def service_email(self) -> str:
        return ""  # nothing to share a local file with


class RoutingSheets:
    """Local ids go to the local client; everything else, including Google-only calls, goes to Google."""

    def __init__(self, google, local: LocalSheets) -> None:
        self.google, self.local = google, local

    def _for(self, sid: str):
        return self.local if is_local(sid) else self.google

    def read(self, sid, tab):
        return self._for(sid).read(sid, tab)

    def update_rows(self, sid, tab, rows):
        return self._for(sid).update_rows(sid, tab, rows)

    def append_rows(self, sid, tab, rows):
        return self._for(sid).append_rows(sid, tab, rows)

    def delete_rows(self, sid, tab, indexes):
        return self._for(sid).delete_rows(sid, tab, indexes)

    def ensure_tab(self, sid, tab, header):
        return self._for(sid).ensure_tab(sid, tab, header)

    def tab_names(self, sid):
        return self._for(sid).tab_names(sid)

    def service_email(self) -> str:
        return self.google.service_email()
