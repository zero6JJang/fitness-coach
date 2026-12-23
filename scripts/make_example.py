"""API 실패 시 보여 줄 예시를 만든다.

계획은 개발 중 미리 써 둔 대본이고(LLM 출력 아님), 검색·검사·수정 단계는 실제 에이전트 코드가 처리한다.
"""
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
import agent  # noqa: E402

PROFILE = {"goal": "건강 유지", "detail": "", "kcal_target": 2000,
           "minutes": {"월": 30, "화": 0, "수": 40, "목": 0, "금": 30, "토": 60, "일": 20},
           "equipment": ["덤벨"], "excluded": ["우유", "땅콩"]}


def day(name, workouts, 아침, 점심, 저녁, 간식=()):
    return {"day": name,
            "workouts": [{"exercise_id": e, "minutes": m} for e, m in workouts],
            "meals": [{"meal": meal, "items": [{"food_id": f, "servings": s} for f, s in items]}
                      for meal, items in (("아침", 아침), ("점심", 점심), ("저녁", 저녁), ("간식", 간식)) if items]}


GOOD = [
    day("월", [("E19", 15), ("E18", 15)], [("F04", 1), ("F46", 1), ("F38", 1), ("F47", 1)],
        [("F09", 1), ("F28", 1)], [("F01", 1), ("F16", 1), ("F32", 1)], [("F39", 1)]),
    day("화", [], [("F05", 1), ("F14", 1), ("F42", 1), ("F46", 1)],
        [("F12", 1), ("F31", 1)], [("F02", 1), ("F25", 1), ("F33", 1)], [("F41", 1), ("F47", 1)]),
    day("수", [("E01", 20), ("E17", 10), ("E11", 10)], [("F06", 1), ("F14", 1), ("F46", 1)],
        [("F10", 1), ("F34", 1)], [("F01", 1), ("F17", 1), ("F31", 1), ("F26", 1)], [("F38", 1), ("F47", 1)]),
    day("목", [], [("F04", 1), ("F46", 1), ("F40", 1), ("F48", 1)],
        [("F09", 1), ("F30", 1)], [("F01", 1), ("F24", 1), ("F32", 1)], [("F39", 1), ("F14", 0.5)]),
    day("금", [("E21", 15), ("E08", 10), ("E14", 5)], [("F05", 1), ("F50", 1), ("F14", 1), ("F41", 1)],
        [("F02", 1), ("F27", 1), ("F35", 1)], [("F08", 1), ("F11", 1)], [("F38", 1), ("F46", 1), ("F47", 1)]),
    day("토", [("E02", 30), ("E10", 15), ("E15", 15)], [("F06", 1), ("F14", 1), ("F39", 1)],
        [("F12", 1), ("F31", 1)], [("F01", 1), ("F18", 1), ("F36", 1), ("F29", 1)], [("F38", 1), ("F48", 1)]),
    day("일", [("E15", 20)], [("F04", 1), ("F46", 1), ("F38", 1), ("F48", 1)],
        [("F10", 1), ("F28", 1), ("F33", 1)], [("F01", 1), ("F20", 1), ("F36", 1), ("F26", 1)], [("F39", 1), ("F47", 1)]),
]


def call(i, name, args):
    return {"type": "function_call", "id": f"c{i}", "name": name, "arguments": args}


def scripted(*turns):
    turns = iter(turns)
    return lambda history: next(turns)


def swap(days, name, **changes):
    days = copy.deepcopy(days)
    target = next(d for d in days if d["day"] == name)
    target.update(changes)
    return days


def main():
    draft = swap(GOOD, "수", workouts=[{"exercise_id": "E01", "minutes": 35}, {"exercise_id": "E17", "minutes": 20}])
    draft[3]["meals"][0]["items"][1] = {"food_id": "F44", "servings": 1}
    llm = scripted(
        [call(1, "search_food", {}), call(2, "search_exercise", {"equipment": "맨몸"}),
         call(3, "search_exercise", {"equipment": "덤벨"})],
        [call(4, "check_plan", {"coach_note": "초안", "days": draft})],
        [call(5, "check_plan", {"coach_note": "근력과 가벼운 유산소를 번갈아 배치하고, 운동이 없는 날은 "
                                "쉬는 날로 두었습니다. 우유 대신 무가당 두유를 사용했습니다.", "days": GOOD})])
    create = list(agent.create_plan(llm, PROFILE))

    base = create[-1]["plan"]
    adjusted = swap(GOOD, "수", workouts=[{"exercise_id": "E01", "minutes": 25}, {"exercise_id": "E14", "minutes": 15}])
    adjusted = swap(adjusted, "토", workouts=[{"exercise_id": "E19", "minutes": 20}, {"exercise_id": "E18", "minutes": 15},
                                             {"exercise_id": "E02", "minutes": 20}])
    message = "어제 운동 못 했고 회식했어"
    llm = scripted(
        [call(1, "search_exercise", {"type": "유산소", "equipment": "맨몸"})],
        [call(2, "check_plan", {"coach_note": "회식 다음 날이라 수요일은 걷기와 스트레칭으로 가볍게 시작합니다. "
                                "못 한 근력 운동은 시간이 넉넉한 토요일에 넣었고, 끼니는 굶지 않고 평소대로 유지합니다.",
                                "days": adjusted[2:]})])
    adjust = list(agent.adjust_plan(llm, PROFILE, base, "수", message))

    for events in (create, adjust):
        for v in events[-1]["check"]["violations"]:
            print(v)
    assert create[-1]["check"]["passed"] and adjust[-1]["check"]["passed"]
    for name, data in (("create", {"events": create}),
                       ("adjust", {"today": "수", "message": message, "events": adjust})):
        path = ROOT / "examples" / f"{name}.json"
        path.write_text(json.dumps({"profile": PROFILE, **data}, ensure_ascii=False, indent=1), encoding="utf-8")
        print("저장:", path)


if __name__ == "__main__":
    main()
