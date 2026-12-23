"""1주 계획 탭: 도구 호출 에이전트의 입력, 진행 과정, 결과 화면."""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import agent
import safety
import tools

MAX_RUNS = 5  # 세션당 계획 생성 + 재조정 횟수
TOOL_LABEL = {"search_food": "음식 검색", "search_exercise": "운동 검색"}


def load_example(name: str) -> dict:
    return json.loads((Path(__file__).parent / "examples" / f"{name}.json").read_text(encoding="utf-8"))


def show_event(e: dict):
    if e["type"] == "tool":
        cond = ", ".join(str(v) for v in e["args"].values()) or "전체"
        st.markdown(f"**{TOOL_LABEL[e['name']]}** `{e['name']}` 조건: {cond} → {e['count']}개")
        if e["names"]:
            st.caption(", ".join(e["names"][:8]) + (" …" if len(e["names"]) > 8 else ""))
    elif e["type"] == "check":
        title = "초안 검사" if e["attempt"] == 1 else f"수정 {e['attempt'] - 1}회차 검사"
        if e["passed"]:
            st.markdown(f"**{title}** `check_plan` 통과")
        else:
            st.markdown(f"**{title}** `check_plan` 위반 {len(e['violations'])}건")
            show_violations(e["violations"])
    elif e["type"] == "revise":
        st.markdown(f"**수정 요청 {e['round']}/{agent.MAX_REVISIONS}** 위반 {e['count']}건을 AI에 돌려줌")


def show_violations(violations: list[dict]):
    st.dataframe(pd.DataFrame(violations).rename(columns={"kind": "종류", "day": "요일", "message": "내용"}),
                 hide_index=True, width="stretch")


def show_plan(plan: dict, profile: dict, adjusted_days=None):
    if plan.get("coach_note"):
        st.info(plan["coach_note"])
    workout_rows, meal_rows, nutrition_rows = [], [], []
    by_day = {d["day"]: d for d in plan["days"] if isinstance(d, dict) and d.get("day") in tools.DAYS}
    for name in tools.DAYS:
        d = by_day.get(name)
        if not d:
            continue
        label = name
        if adjusted_days:
            label += "·재조정" if name in adjusted_days else "·유지"
        workouts = [w for w in d.get("workouts", []) if w.get("exercise_id") in tools.EXERCISES.index]
        for w in workouts:
            ex = tools.EXERCISES.loc[w["exercise_id"]]
            workout_rows.append({"요일": label, "운동": ex["name"], "시간(분)": f"{w['minutes']:g}",
                                 "종류": ex["type"], "장비": ex["equipment"], "요령": ex["tip"]})
        if not workouts:
            workout_rows.append({"요일": label, "운동": "휴식"})
        row = {"요일": label}
        for meal in d.get("meals", []):
            row[meal["meal"]] = ", ".join(
                f"{tools.FOODS.loc[i['food_id']]['name']} ×{i['servings']:g}"
                for i in meal["items"] if i["food_id"] in tools.FOODS.index)
        meal_rows.append(row)
        n = tools.day_nutrition(d)
        nutrition_rows.append({"요일": label, "열량(kcal)": round(n["kcal"]),
                               **{f"{k}(%)": round(v) for k, v in tools.macro_percent(n).items()},
                               "운동(분)": sum(w["minutes"] for w in workouts),
                               "가능 시간(분)": profile["minutes"][name]})
    t1, t2, t3 = st.tabs(["운동", "식단", "하루 합계"])
    t1.table(pd.DataFrame(workout_rows, dtype=object).fillna("").set_index("요일"))
    meals = pd.DataFrame(meal_rows)
    t2.table(meals[[c for c in ["요일", *tools.MEALS] if c in meals]].fillna("").set_index("요일"))
    t2.caption("×1은 음식 DB의 1인분입니다.")
    t3.dataframe(pd.DataFrame(nutrition_rows), hide_index=True, width="stretch")
    st.caption("※ 열량과 영양 수치는 일반적인 1인분을 기준으로 한 **근사치**이며 실제와 다를 수 있습니다.")


def show_result(r: dict):
    final = r["events"][-1]
    if r["example"]:
        st.warning(f"**예시** {r['error']} 아래는 미리 저장해 둔 예시이며, 입력하신 조건으로 만든 결과가 아닙니다. "
                   "계획은 AI 실행 결과가 아니라 개발 중 미리 써 둔 것이고, 검사 결과만 실제 검사 코드로 계산했습니다.")
        p = r["profile"]
        st.caption(f"예시 조건: 목표 {p['goal']}, {p['kcal_target']}kcal, 장비 {', '.join(p['equipment'])}, "
                   f"제외 {', '.join(p['excluded'])}" + (f", 입력 \"{r['message']}\"" if r.get("message") else ""))
    with st.expander("에이전트 진행 과정", expanded=True):
        for e in r["events"]:
            show_event(e)
    if final["type"] == "refused":
        st.error(final["message"])
        return
    if final["check"]["passed"]:
        st.success(f"모든 검사를 통과했습니다. (수정 {final['revisions']}회)")
    else:
        st.error(f"수정 {final['revisions']}회 후에도 위반 {len(final['check']['violations'])}건이 남았습니다. "
                 "아래 항목은 직접 조정해 주세요.")
        show_violations(final["check"]["violations"])
    show_plan(final["plan"], r["profile"], final.get("adjusted_days"))


def execute(kind: str, profile: dict, make_events, api_key: str, **extra) -> dict:
    """에이전트를 돌리며 과정을 바로 보여 준다. API가 실패하면 저장된 예시로 바꾼다."""
    st.session_state.plan_runs += 1
    events = []
    with st.status("AI가 계획을 만드는 중입니다…", expanded=True) as status:
        try:
            for e in make_events(agent.GeminiLLM(api_key)):
                events.append(e)
                show_event(e)
            status.update(label="완료", state="complete")
            return {"example": False, "profile": profile, "events": events, **extra}
        except agent.AgentError as err:
            status.update(label="AI 호출 실패", state="error")
            return {"example": True, "error": str(err), **load_example(kind)}


def keep(store: dict, result: dict):
    """성공한 계획만 저장한다. 예시와 거절은 기존 계획을 덮어쓰지 않도록 따로 둔다."""
    if result["example"] or result["events"][-1]["type"] == "refused":
        st.session_state.plan_notice = result
    else:
        store["plan"] = result
        st.session_state.pop("plan_notice", None)
    st.rerun()


def render(store: dict, user: dict, api_key: str):
    st.session_state.setdefault("plan_runs", 0)
    left = MAX_RUNS - st.session_state.plan_runs
    st.caption("AI가 음식·운동 DB를 검색해 1주 계획을 만들고, 검사 코드가 찾은 위반을 최대 3회 고칩니다. "
               f"목표({user['goal']})와 하루 {user['kcal_target']}kcal는 '내 정보'에서 가져옵니다. "
               f"남은 실행 횟수 {left}/{MAX_RUNS}")

    with st.expander("계획 조건", expanded=not store["plan"]):
        detail = st.text_input("목표 상세 (선택)", placeholder="예: 3개월 동안 5kg 감량", max_chars=100)
        st.markdown("**요일별 운동 가능 시간 (분)**")
        minutes = {}
        for col, d in zip(st.columns(7), tools.DAYS):
            minutes[d] = col.number_input(d, 0, 180, 60 if d in "토일" else 30, 10)
        equipment = st.multiselect("장비 (맨몸은 기본 포함)",
                                   [e for e in tools.EXERCISES["equipment"].unique() if e != "맨몸"],
                                   placeholder="없음")
        excluded_text = st.text_input("못 먹는 음식 (쉼표로 구분)", placeholder="예: 우유, 땅콩, 돼지고기", max_chars=100)
        excluded = list(dict.fromkeys(t.strip() for t in excluded_text.split(",") if t.strip()))
        for term, foods in tools.excluded_foods(excluded).items():
            st.caption(f"제외 '{term}': {', '.join(foods)}" if foods
                       else f"⚠️ '{term}'에 해당하는 음식이 DB에 없습니다. 표기를 확인하세요.")
        create = st.button("1주 계획 만들기", type="primary", disabled=left <= 0)

    if create:
        block = None if any(minutes.values()) else "운동 가능 시간을 하루 이상 입력해 주세요."
        block = block or safety.screen(f"{detail} {excluded_text}")
        if block:
            st.error(block)
        else:
            profile = {"goal": user["goal"], "detail": detail, "kcal_target": user["kcal_target"],
                       "minutes": minutes, "equipment": equipment, "excluded": excluded}
            keep(store, execute("create", profile, lambda llm: agent.create_plan(llm, profile), api_key))

    notice = st.session_state.get("plan_notice")
    shown = notice or store["plan"]
    if not shown:
        return
    show_result(shown)
    if notice and store["plan"] and st.button("닫고 내 계획 보기"):
        del st.session_state.plan_notice
        st.rerun()
    if shown["events"][-1]["type"] != "final":
        return

    st.subheader("남은 요일 재조정")
    with st.form("adjust"):
        weekday = datetime.now(ZoneInfo("Asia/Seoul")).weekday()
        today = st.selectbox("오늘 요일", tools.DAYS, index=weekday,
                             help="오늘부터 일요일까지만 바꾸고, 지난 요일은 그대로 둡니다.")
        message = st.text_input("무슨 일이 있었나요?", placeholder="어제 운동 못 했고 회식했어", max_chars=200)
        submitted = st.form_submit_button("재조정", disabled=left <= 0)
    if submitted:
        block = "상황을 입력해 주세요." if not message.strip() else safety.screen(message)
        if block:
            st.error(block)
        else:
            plan, profile = shown["events"][-1]["plan"], shown["profile"]
            keep(store, execute("adjust", profile,
                                lambda llm: agent.adjust_plan(llm, profile, plan, today, message),
                                api_key, message=message))
