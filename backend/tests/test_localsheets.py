import os

import pytest

from chakra_backend.errors import ChakraError
from chakra_backend.localsheets import LIMIT, LocalSheets, RoutingSheets

SID = "local:studio/test.xlsx"


@pytest.fixture
def sheets(tmp_path):
    return LocalSheets(tmp_path)


def test_ensure_tab_created_then_existing(sheets):
    assert sheets.ensure_tab(SID, "Backlog", ["id", "title"]) is True
    assert sheets.ensure_tab(SID, "Backlog", ["id", "title"]) is False
    assert sheets.read(SID, "Backlog") == [["id", "title"]]
    assert sheets.tab_names(SID) == ["Backlog"]


def test_ensure_tab_adds_missing_header_columns(sheets):
    sheets.ensure_tab(SID, "T", ["id"])
    assert sheets.ensure_tab(SID, "T", ["id", "name"]) is False
    assert sheets.read(SID, "T")[0] == ["id", "name"]


def test_round_trip_update_append_delete(sheets):
    sheets.ensure_tab(SID, "T", ["id", "name"])
    sheets.append_rows(SID, "T", [["1", "a"], ["2", "b"], ["3", "c"]])
    sheets.update_rows(SID, "T", {2: ["2", "B"]})
    sheets.delete_rows(SID, "T", [1, 3])
    assert sheets.read(SID, "T") == [["id", "name"], ["2", "B"]]


def test_read_missing_tab_or_file_is_unavailable(sheets):
    with pytest.raises(ChakraError) as e:
        sheets.read(SID, "Nope")
    assert e.value.code == "sheets_unavailable"
    sheets.ensure_tab(SID, "T", ["id"])
    with pytest.raises(ChakraError):
        sheets.read(SID, "Nope")


def test_formula_text_is_stored_as_text(sheets):
    sheets.ensure_tab(SID, "T", ["id", "name"])
    sheets.append_rows(SID, "T", [["1", "=1+1"], ["2", "@x"], ["3", "-5"]])
    rows = sheets.read(SID, "T")
    assert [r[1] for r in rows[1:]] == ["=1+1", "@x", "-5"]
    from openpyxl import load_workbook
    ws = load_workbook(sheets.path(SID))["T"]
    assert ws["B2"].data_type == "s"


def test_field_over_limit_is_rejected_naming_column(sheets):
    sheets.ensure_tab(SID, "T", ["id", "inputs"])
    with pytest.raises(ChakraError) as e:
        sheets.append_rows(SID, "T", [["1", "x" * (LIMIT + 1)]])
    assert e.value.code == "validation_failed" and "inputs" in e.value.message and str(LIMIT) in e.value.message
    assert sheets.read(SID, "T") == [["id", "inputs"]]


def test_locked_file_reports_unavailable_and_keeps_original(sheets, monkeypatch):
    sheets.ensure_tab(SID, "T", ["id"])
    sheets.append_rows(SID, "T", [["1"]])
    real = os.replace

    def locked(_src, _dst):
        raise PermissionError("locked")

    monkeypatch.setattr(os, "replace", locked)
    with pytest.raises(ChakraError) as e:
        sheets.append_rows(SID, "T", [["2"]])
    assert e.value.code == "sheets_unavailable" and "test.xlsx" in e.value.message
    monkeypatch.setattr(os, "replace", real)
    assert sheets.read(SID, "T") == [["id"], ["1"]]
    assert not list(sheets.path(SID).parent.glob("*.tmp"))  # the temporary file is cleaned up
    sheets.append_rows(SID, "T", [["2"]])  # works once unlocked
    assert sheets.read(SID, "T")[-1] == ["2"]


def test_path_cannot_escape_root(sheets):
    for bad in ("local:../evil.xlsx", "local:/abs.xlsx", "local:a/../../evil.xlsx"):
        with pytest.raises(ChakraError):
            sheets.path(bad)


def test_routing_by_prefix(tmp_path):
    calls = []

    class G:
        def read(self, sid, tab):
            calls.append(("google", sid, tab))
            return [["x"]]

        def service_email(self):
            return "sa@x"

    r = RoutingSheets(G(), LocalSheets(tmp_path))
    assert r.read("abc123", "T") == [["x"]] and calls == [("google", "abc123", "T")]
    r.ensure_tab(SID, "T", ["id"])
    assert r.read(SID, "T") == [["id"]] and len(calls) == 1
    assert r.service_email() == "sa@x"
