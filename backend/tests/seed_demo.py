"""Seed CHAKRA_HOME with a synced cache from the test fakes, for the Electron e2e run: python tests/seed_demo.py <dir>"""
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parent.parent / "src")]
from conftest import Env  # noqa: E402

e = Env(Path(sys.argv[1]))
e.sheets.tabs["App"] += [["chakra-demo", "Chakra Demo", "", "", "active", "100"], ["APP003", "Rita", "", "", "active", "100"],
                         ["APP004", "Mula", "", "", "active", "100"]]  # the host, an app Asha may open, one she may not
e.sheets.tabs["AppEmployee"] += [["e1", "chakra-demo", "active", "100"], ["e1", "APP003", "active", "100"]]
for c in e.registry.contents.values():  # header-only tabs for contents the fake lacks
    e.sheets.tabs.setdefault(c.tab, [[*c.columns, *(["sync"] if c.writable else [])]])
e.call("sync", "run")
