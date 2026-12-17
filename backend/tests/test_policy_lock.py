import sqlite3

from chakra_backend import policy


def test_seeding_the_defaults_leaves_the_database_unlocked(tmp_path):
    db = sqlite3.connect(tmp_path / "s.sqlite")
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE policy (id TEXT PRIMARY KEY, scope TEXT, kind TEXT, name TEXT, data TEXT)")
    db.commit()
    for _ in range(2):  # the second call inserts nothing, and must not hold a lock either
        policy.rows(db, "handover")
        assert not db.in_transaction
        other = sqlite3.connect(tmp_path / "s.sqlite", timeout=0)
        other.execute("BEGIN IMMEDIATE")
        other.rollback()
