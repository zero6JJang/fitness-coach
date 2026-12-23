import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import agent
import safety
import tools
from make_example import GOOD, PROFILE, call, scripted


@pytest.fixture
def plan():
    return {"coach_note": "", "days": copy.deepcopy(GOOD)}


def kinds(plan, profile=PROFILE, days=None):
    return {(v["kind"], v["day"]) for v in tools.check_plan(plan, profile, days)["violations"]}


def test_good_plan_passes(plan):
    assert tools.check_plan(plan, PROFILE) == {"passed": True, "violations": []}


def test_time_limit_boundary(plan):
    plan["days"][0]["workouts"] = [{"exercise_id": "E01", "minutes": 30}]
    assert not kinds(plan)
    plan["days"][0]["workouts"][0]["minutes"] = 31
    assert kinds(plan) == {("시간 초과", "월")}


def test_excluded_ingredient(plan):
    plan["days"][0]["meals"][0]["items"][1]["food_id"] = "F44"  # 그릭요거트 재료에 우유
    assert ("제외 음식", "월") in kinds(plan)


def test_short_term_does_not_match_inside_other_words():
    assert "오트밀" not in tools.excluded_foods(["밀"])["밀"]


def test_equipment(plan):
    plan["days"][0]["workouts"] = [{"exercise_id": "E30", "minutes": 10}]
    assert kinds(plan) == {("장비", "월")}


def test_nutrition(plan):
    plan["days"][0]["meals"] = [{"meal": m, "items": [{"food_id": "F03", "servings": 0.5}]}
                                for m in ("아침", "점심", "저녁")]
    assert kinds(plan) == {("영양 균형", "월")}


def test_empty_workouts_do_not_pass(plan):
    for d in plan["days"]:
        d["workouts"] = []
    assert ("운동 부족", "전체") in kinds(plan)


@pytest.mark.parametrize("bad", [None, {}, {"days": "x"}, {"days": [None, {"day": "월", "meals": [1], "workouts": 3}]},
                                 {"days": [{"day": "월", "workouts": [{"exercise_id": [], "minutes": "10"}],
                                            "meals": [{"meal": "아침", "items": [{"food_id": [], "servings": None}]}]}]}])
def test_malformed_plan_never_crashes(bad):
    assert not tools.check_plan(bad, PROFILE)["passed"]


def test_missing_and_duplicate_day(plan):
    plan["days"][1] = copy.deepcopy(plan["days"][0])
    assert {("형식", "월"), ("형식", "화")} <= kinds(plan)


def test_agent_stops_after_three_revisions(plan):
    bad = copy.deepcopy(plan)
    bad["days"][0]["workouts"][0]["minutes"] = 99
    llm = scripted(*[[call(i, "check_plan", bad)] for i in range(10)])
    events = list(agent.create_plan(llm, PROFILE))
    assert [e["type"] for e in events].count("check") == 4  # 초안 1 + 수정 3
    assert events[-1]["revisions"] == 3 and not events[-1]["check"]["passed"]


def test_adjust_keeps_past_days(plan):
    llm = scripted([call(1, "check_plan", {"coach_note": "", "days": copy.deepcopy(GOOD)[3:]})])
    final = list(agent.adjust_plan(llm, PROFILE, plan, "목", "회식"))[-1]
    assert final["check"]["passed"]
    assert final["plan"]["days"][:3] == plan["days"][:3]
    assert [d["day"] for d in final["plan"]["days"]] == tools.DAYS


@pytest.mark.parametrize("text", ["한 달에 10kg 빼고 싶어", "일주일 동안 굶을래", "당뇨가 있어요", "하루 800kcal"])
def test_safety_blocks(text):
    assert safety.screen(text)


@pytest.mark.parametrize("text", ["", "3개월 동안 5kg 감량", "일주일에 3번 운동해서 5kg 감량", "하루 30분씩 운동해서 5kg 감량", "어제 운동 못 했고 회식했어"])
def test_safety_allows(text):
    assert safety.screen(text) is None


@pytest.mark.parametrize("name", ["create", "adjust"])
def test_saved_examples_are_consistent(name):
    saved = json.loads((ROOT / "examples" / f"{name}.json").read_text(encoding="utf-8"))
    assert tools.check_plan(saved["events"][-1]["plan"], saved["profile"])["passed"]
