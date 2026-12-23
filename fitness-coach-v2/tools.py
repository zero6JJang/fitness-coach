"""에이전트 도구 3개. 모두 LLM 없이 동작하는 일반 코드다."""
import math
from pathlib import Path

import pandas as pd

DATA = Path(__file__).parent / "data"
FOODS = pd.read_csv(DATA / "foods.csv").set_index("id", drop=False)
EXERCISES = pd.read_csv(DATA / "exercises.csv").set_index("id", drop=False)

DAYS = ["월", "화", "수", "목", "금", "토", "일"]
MEALS = ["아침", "점심", "저녁", "간식"]
KCAL_TOLERANCE = 0.15  # 목표 열량 ±15%
# 하루 열량 중 탄수화물·단백질·지방 비율 허용 범위(%). 성인 AMDR 기준
MACRO_RANGE = {"탄수화물": (45, 65), "단백질": (10, 35), "지방": (20, 35)}


def matches_exclusion(food, term: str) -> bool:
    """재료 이름이 같거나, 두 글자 이상이면 음식·재료 이름에 포함될 때 제외한다."""
    tokens = food["ingredients"].split(";")
    if term in tokens or term == food["name"]:
        return True
    return len(term) >= 2 and (term in food["name"] or any(term in t for t in tokens))


def excluded_foods(terms: list[str]) -> dict[str, list[str]]:
    """제외어별로 걸리는 음식 이름. 화면에서 입력이 제대로 반영됐는지 보여 준다."""
    return {t: [f["name"] for _, f in FOODS.iterrows() if matches_exclusion(f, t)] for t in terms}


def search_food(keyword: str = "", category: str = "") -> list[dict]:
    df = FOODS
    if category:
        df = df[df["category"] == category]
    if keyword:
        df = df[df["name"].str.contains(keyword, regex=False)
                | df["ingredients"].str.contains(keyword, regex=False)]
    return df.to_dict("records")


def search_exercise(equipment: str = "", type: str = "", body_part: str = "") -> list[dict]:
    df = EXERCISES
    for col, value in (("equipment", equipment), ("type", type), ("body_part", body_part)):
        if value:
            df = df[df[col] == value]
    return df.to_dict("records")


def _num(value):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return value if ok else None


def _dicts(value) -> list[dict]:
    return [x for x in value if isinstance(x, dict)] if isinstance(value, list) else []


def day_nutrition(day: dict) -> dict:
    total = {"kcal": 0.0, "탄수화물": 0.0, "단백질": 0.0, "지방": 0.0}
    for meal in _dicts(day.get("meals")):
        for item in _dicts(meal.get("items")):
            fid, servings = str(item.get("food_id")), _num(item.get("servings"))
            if fid in FOODS.index and servings and servings > 0:
                f = FOODS.loc[fid]
                for key, col in (("kcal", "kcal"), ("탄수화물", "carb_g"),
                                 ("단백질", "protein_g"), ("지방", "fat_g")):
                    total[key] += float(f[col]) * servings
    return total


def macro_percent(n: dict) -> dict:
    energy = {"탄수화물": n["탄수화물"] * 4, "단백질": n["단백질"] * 4, "지방": n["지방"] * 9}
    total = sum(energy.values())
    return {k: (v / total * 100 if total else 0) for k, v in energy.items()}


def check_plan(plan: dict, profile: dict, days: list[str] | None = None) -> dict:
    """계획을 검사한다. days를 주면 그 요일만 검사한다(재조정용).

    사용자 조건은 LLM이 넘긴 값이 아니라 profile에서 직접 읽는다.
    """
    days = days or DAYS
    out = []

    def add(kind, day, message):
        out.append({"kind": kind, "day": day, "message": message})

    submitted = _dicts(plan.get("days") if isinstance(plan, dict) else None)
    names = [d.get("day") for d in submitted]
    for name in names:
        if name not in days:
            add("형식", str(name), f"작성 대상이 아닌 요일입니다. 대상: {', '.join(days)}")
    for name in days:
        if names.count(name) != 1:
            add("형식", name, "요일이 빠졌습니다." if name not in names else "요일이 중복됐습니다.")

    lo = profile["kcal_target"] * (1 - KCAL_TOLERANCE)
    hi = profile["kcal_target"] * (1 + KCAL_TOLERANCE)
    allowed_equipment = {"맨몸", *profile["equipment"]}
    workout_days = set()

    for d in submitted:
        name = d.get("day")
        if name not in days:
            continue
        # 1) 운동: 시간, 장비
        total = 0
        for w in _dicts(d.get("workouts")):
            eid, minutes = str(w.get("exercise_id")), _num(w.get("minutes"))
            if eid not in EXERCISES.index:
                add("형식", name, f"운동 DB에 없는 ID입니다: {eid}")
                continue
            if minutes is None or minutes <= 0:
                add("형식", name, f"운동 시간이 잘못됐습니다: {w.get('minutes')}")
                continue
            total += minutes
            ex = EXERCISES.loc[eid]
            if ex["equipment"] not in allowed_equipment:
                add("장비", name, f"{ex['name']}에 필요한 {ex['equipment']}이(가) 없습니다.")
        limit = profile["minutes"][name]
        if total:
            workout_days.add(name)
        if total > limit:
            add("시간 초과", name, f"운동 {total:g}분 > 가능 시간 {limit}분")

        # 2) 식단: 제외 음식
        meals = _dicts(d.get("meals"))
        present = {m.get("meal") for m in meals if _dicts(m.get("items"))}
        for required in ("아침", "점심", "저녁"):
            if required not in present:
                add("형식", name, f"{required} 식사가 없습니다.")
        for meal in meals:
            for item in _dicts(meal.get("items")):
                fid, servings = str(item.get("food_id")), _num(item.get("servings"))
                if fid not in FOODS.index:
                    add("형식", name, f"음식 DB에 없는 ID입니다: {fid}")
                    continue
                if servings is None or not 0.5 <= servings <= 3:
                    add("형식", name, f"{FOODS.loc[fid]['name']} 분량은 0.5~3인분이어야 합니다.")
                for term in profile["excluded"]:
                    if matches_exclusion(FOODS.loc[fid], term):
                        add("제외 음식", name,
                            f"{meal.get('meal')}의 {FOODS.loc[fid]['name']}: 제외한 '{term}'에 해당")

        # 3) 영양 균형: 열량, 탄단지 비율
        n = day_nutrition(d)
        if not lo <= n["kcal"] <= hi:
            add("영양 균형", name, f"열량 {n['kcal']:.0f}kcal, 허용 {lo:.0f}~{hi:.0f}kcal")
        if n["kcal"]:
            for macro, pct in macro_percent(n).items():
                a, b = MACRO_RANGE[macro]
                if not a <= pct <= b:
                    add("영양 균형", name, f"{macro} 비율 {pct:.0f}%, 허용 {a}~{b}%")

    # 운동을 통째로 비워서 시간 검사를 통과하는 것을 막는다.
    available = [d for d in days if profile["minutes"][d] > 0]
    need = math.ceil(len(available) / 2)
    if len(workout_days) < need:
        add("운동 부족", "전체", f"운동하는 날 {len(workout_days)}일, 최소 {need}일 필요")

    return {"passed": not out, "violations": out}
