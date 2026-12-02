"""Live comments in the store (v24 Task 3), on SQLite and Postgres: add, list visible newest first,
report, hide, withdraw, close a thread, and account deletion. Made-up text."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from demo_target import store_at

from demo_server.seed import ACCOUNTS
from demo_server.store import Store

NOW = datetime(2026, 12, 1, 22, tzinfo=UTC)


def store(tmp_path: Path) -> Store:
    found = Store(store_at(tmp_path))
    for account in ACCOUNTS:
        found.add_account(account)
    return found


def test_comments_list_newest_first_and_only_visible(tmp_path: Path) -> None:
    db = store(tmp_path)
    first = db.add_comment("t1", "student_sam", "Police tape at Dunn", "visible", True, NOW)
    db.add_comment("t1", "student_alex", "Made-up held one", "held", True, NOW)
    second = db.add_comment("t1", "student_sam", "Road closed at 7th", "visible", True, NOW)
    db.add_comment("t2", "student_sam", "Other thread", "visible", True, NOW)
    shown = db.comments_of("t1")
    assert [c["id"] for c in shown] == [second, first]
    assert shown[0]["text"] == "Road closed at 7th" and shown[0]["test_only"] is True
    assert [c["text"] for c in db.comments_in(("held", "hidden"))] == ["Made-up held one"]
    assert db.posted("student_sam", "t1") == (2, NOW)
    assert db.posted("student_alex", "t2") == (0, NOW)


def test_reports_count_distinct_people_and_states_change(tmp_path: Path) -> None:
    db = store(tmp_path)
    cid = db.add_comment("t1", "student_sam", "Made-up", "visible", True, NOW)
    assert db.report_comment(cid, "student_alex", NOW) == 1
    assert db.report_comment(cid, "student_alex", NOW) is None  # once per person
    assert db.report_comment(cid, "parent_mom", NOW) == 2
    assert db.set_comment_state(cid, "hidden")
    assert db.comments_of("t1") == [] and db.comment(cid)["state"] == "hidden"  # type: ignore[index]
    assert not db.withdraw_comment(cid, "student_alex")  # only the poster
    assert db.withdraw_comment(cid, "student_sam") and db.comment(cid) is None


def test_threads_open_by_default_and_close(tmp_path: Path) -> None:
    db = store(tmp_path)
    assert db.comments_open("t1")
    db.set_comments_open("t1", False)
    assert not db.comments_open("t1") and db.comments_open("t2")
    db.set_comments_open("t1", True)
    assert db.comments_open("t1")


def test_deleting_an_account_removes_its_comments_and_reports(tmp_path: Path) -> None:
    db = store(tmp_path)
    own = db.add_comment("t1", "student_sam", "Made-up", "visible", True, NOW)
    other = db.add_comment("t1", "student_alex", "Made-up two", "visible", True, NOW + timedelta(1))
    db.report_comment(other, "student_sam", NOW)
    db.report_comment(own, "student_alex", NOW)
    sam = db.account("student_sam")
    assert sam is not None
    db.delete_account(sam)
    assert db.comment(own) is None
    assert db.report_comment(other, "student_alex", NOW) == 1  # Sam's report went with Sam


def test_comments_go_24_hours_after_the_alert_closes(tmp_path: Path) -> None:
    from campus_safety.official.alerts import OfficialAlert

    db = store(tmp_path)

    def alert(status: str) -> OfficialAlert:
        return OfficialAlert("feed", "web_page", "DRILL: Made-up.", "drill", None, status)

    db.add_alert("a1", alert("Severe"), NOW, "t1")
    db.add_alert("a2", alert("Normal"), NOW + timedelta(minutes=30), "t1")  # IU's all-clear
    db.add_alert("a3", alert("Severe"), NOW + timedelta(hours=20), "t2")  # still live
    old = db.add_comment("t1", "student_sam", "Made-up", "visible", True, NOW)
    db.report_comment(old, "student_alex", NOW)
    db.set_comments_open("t1", False)
    live = db.add_comment("t2", "student_sam", "Made-up live", "visible", True, NOW)
    assert db.expire_comments(NOW + timedelta(hours=24), 24) == 0  # 23.5 h after the all-clear
    assert db.expire_comments(NOW + timedelta(hours=25), 24) == 1
    assert db.comment(old) is None and db.comments_open("t1")  # flag gone: default again
    assert db.comment(live) is not None
