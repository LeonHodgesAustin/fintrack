"""Tests for the daily budget pacing alert (fintrack.alerts.check_budget_pacing)."""

from datetime import date

import pytest

from fintrack.alerts import P_INFO, P_URGENT, P_WARNING, check_budget_pacing, run_all_checks
from fintrack.db import (
    get_connection,
    insert_item,
    migrate,
    set_budget_target,
    upsert_account,
    upsert_transaction,
)

TODAY = date(2026, 11, 15)  # day 15 of a 30-day month


@pytest.fixture()
def db(tmp_path):
    path = str(tmp_path / "test.db")
    migrate(path)
    conn = get_connection(path)
    insert_item(conn, "item-1", "access-sandbox-xxx", "Test Bank")
    upsert_account(conn, "acct-1", "item-1", "Checking", "depository", "checking")
    conn.commit()
    yield conn
    conn.close()


def _txn(conn, txn_id, day, amount, merchant, category, pending=False):
    upsert_transaction(
        conn, txn_id, "acct-1", day, amount, merchant, merchant.upper(),
        category, "", 0.9, "rules", pending, "{}",
    )


def test_no_targets_means_no_alert(db):
    _txn(db, "t1", "2026-11-02", 50.0, "DoorDash", "FOOD_AND_DRINK")
    db.commit()
    assert check_budget_pacing(db, today=TODAY) == []


def test_on_track_is_info(db):
    set_budget_target(db, "FOOD_AND_DRINK", 1000.0)
    _txn(db, "t1", "2026-11-02", 300.0, "Harris Teeter", "FOOD_AND_DRINK")
    db.commit()
    [alert] = check_budget_pacing(db, today=TODAY)
    assert alert["priority"] == P_INFO
    assert alert["title"] == "Budget: all targets on track"
    assert "Day 15 of 30 (15 left)" in alert["body"]
    # $700 left over 15 days
    assert "$47/day left" in alert["body"]
    assert "Top:" not in alert["body"]


def test_projected_over_is_warning_and_names_merchants(db):
    set_budget_target(db, "FOOD_AND_DRINK", 1000.0)
    _txn(db, "t1", "2026-11-03", 400.0, "DoorDash", "FOOD_AND_DRINK")
    _txn(db, "t2", "2026-11-10", 200.0, "DoorDash", "FOOD_AND_DRINK")
    _txn(db, "t3", "2026-11-12", 50.0, "The Melt", "FOOD_AND_DRINK")
    db.commit()
    [alert] = check_budget_pacing(db, today=TODAY)
    assert alert["priority"] == P_WARNING
    assert alert["title"] == "Budget: FOOD_AND_DRINK on pace to go over"
    assert "on pace for $1,300" in alert["body"]
    assert "Top: DoorDash $600 (2x), The Melt $50 (1x)" in alert["body"]


def test_already_over_is_urgent(db):
    set_budget_target(db, "ENTERTAINMENT", 100.0)
    set_budget_target(db, "FOOD_AND_DRINK", 1000.0)
    for i in range(8):
        _txn(db, f"tw{i}", f"2026-11-{i + 1:02d}", 13.5, "Twitch", "ENTERTAINMENT")
    _txn(db, "f1", "2026-11-02", 100.0, "Harris Teeter", "FOOD_AND_DRINK")
    db.commit()
    [alert] = check_budget_pacing(db, today=TODAY)
    assert alert["priority"] == P_URGENT
    assert alert["title"] == "Budget: ENTERTAINMENT over target"
    assert "ENTERTAINMENT: $108 of $100 (108%), OVER by $8" in alert["body"]
    assert "Top: Twitch $108 (8x)" in alert["body"]
    assert "FOOD_AND_DRINK: $100 of $1,000 (10%), on track" in alert["body"]


def test_pending_and_other_months_are_ignored(db):
    set_budget_target(db, "ENTERTAINMENT", 100.0)
    _txn(db, "p1", "2026-11-05", 500.0, "Steam", "ENTERTAINMENT", pending=True)
    _txn(db, "o1", "2026-10-20", 500.0, "Steam", "ENTERTAINMENT")
    _txn(db, "ok", "2026-11-05", 10.0, "Steam", "ENTERTAINMENT")
    db.commit()
    [alert] = check_budget_pacing(db, today=TODAY)
    assert alert["priority"] == P_INFO
    assert "$10 of $100" in alert["body"]


def test_last_day_of_month_omits_daily_allowance(db):
    set_budget_target(db, "FOOD_AND_DRINK", 1000.0)
    _txn(db, "t1", "2026-11-02", 300.0, "Harris Teeter", "FOOD_AND_DRINK")
    db.commit()
    [alert] = check_budget_pacing(db, today=date(2026, 11, 30))
    assert "(0 left)" in alert["body"]
    assert "/day left" not in alert["body"]


def test_run_all_checks_can_turn_pacing_off(db):
    set_budget_target(db, "FOOD_AND_DRINK", 1000.0)
    db.commit()
    with_pacing = run_all_checks(db, [], budget_pacing=True)
    without = run_all_checks(db, [], budget_pacing=False)
    assert any(a["type"] == "budget_pacing" for a in with_pacing)
    assert not any(a["type"] == "budget_pacing" for a in without)
