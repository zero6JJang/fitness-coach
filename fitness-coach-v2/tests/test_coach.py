import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import coach

ITEM = {"name": "밥", "amount": "1공기", "kcal": 310, "carb_g": 69, "protein_g": 6, "fat_g": 0.6}


@pytest.fixture
def store():
    s = coach.empty_store()
    s["profile"] = coach.build_profile(170, 70, 65, True, False)
    s["meals"] = [{"id": "a", "date": "2026-12-23", "meal": "점심", "source": "AI 추정", "items": [ITEM, ITEM]}]
    s["workouts"] = [{"id": "b", "date": "2026-12-22", "name": "스쿼트", "minutes": 20, "sets": 3}]
    return s


def test_targets():
    p = coach.build_profile(170, 70, 65, True, False)
    assert (p["goal"], p["kcal_target"]) == ("체중 감량", 1700)
    assert coach.build_profile(150, 42, 42, True, False)["kcal_target"] == 1500  # 하한
    assert coach.targets(p) == {"kcal": 1700, "carb_g": 212, "protein_g": 85, "fat_g": 57}


def test_workout_raises_that_days_target(store):
    store["profile"] = coach.build_profile(170, 65, 65, True, False)
    store["workouts"] = [{"id": "b", "date": "2026-12-22", "name": "덤벨 로우", "minutes": 90, "sets": 3}]
    assert coach.day_targets(store, "2026-12-22")["kcal"] == 1950 + 240
    assert coach.day_targets(store, "2026-12-23")["kcal"] == 1950
    store["workouts"][0]["minutes"] = 300
    store["workouts"][0]["name"] = "줄넘기"
    assert coach.day_bonus(store, "2026-12-22") == coach.MAX_BONUS


def test_totals_and_round_trip(store):
    assert coach.day_totals(store, "2026-12-23")["kcal"] == 620
    assert coach.day_totals(store, "2026-12-24")["kcal"] == 0
    assert coach.parse_store(json.dumps(store)) == store


@pytest.mark.parametrize("raw", ["", None, "{", "[]", '{"profile": 1, "meals": [1, {"id": "x"}], "plan": {"events": []}}'])
def test_broken_storage_gives_empty(raw):
    assert coach.parse_store(raw) == coach.empty_store()


def test_bad_numbers_dropped():
    bad = [{**ITEM, "kcal": -1}, {**ITEM, "kcal": 99999}, {**ITEM, "fat_g": "3"}, {**ITEM, "name": ""}]
    assert coach.clean_items([ITEM, *bad]) == [ITEM]


def test_signature_changes_with_records(store):
    before = coach.signature(store)
    store["feedback"] = {"any": "x"}
    assert coach.signature(store) == before
    store["workouts"][0]["sets"] = 4
    assert coach.signature(store) != before


def test_feedback_input_covers_seven_days(store):
    store["workouts"].append({"id": "c", "date": "2026-12-16", "name": "옛 기록", "minutes": 5, "sets": 0})
    data = coach.feedback_input(store, date(2026, 12, 23))
    assert [d["날짜"] for d in data["최근 7일 기록"]] == ["2026-12-22", "2026-12-23"]
    assert data["오늘 남은 양(음수는 초과)"]["kcal"] == 1700 - 620
