import hmac
import json
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

import agent
import coach
import safety
import storage
import tools
import tray
import ui_analysis
import ui_week

MAX_AI_CALLS = 30  # 세션당 식단·운동 추정 + 피드백 횟수
KST = ZoneInfo("Asia/Seoul")

st.set_page_config(page_title="운동·식단 코치", page_icon="🍚", layout="wide")
st.html("<style>.stMainBlockContainer{max-width:1120px;padding-top:3.5rem}</style>")


def secret(name: str) -> str:
    try:
        return str(st.secrets.get(name, ""))
    except FileNotFoundError:
        return ""


def login():
    if st.session_state.get("ok"):
        return
    st.title("운동·식단 코치")
    password = secret("APP_PASSWORD")
    if not password or password.startswith("여기에"):
        st.error("APP_PASSWORD가 설정되지 않았습니다. secrets.toml.example을 참고해 설정해 주세요.")
        st.stop()
    with st.form("login"):
        typed = st.text_input("접속 암호", type="password")
        if st.form_submit_button("들어가기"):
            if hmac.compare_digest(typed.encode(), password.encode()):
                st.session_state.ok = True
                st.rerun()
            st.error("암호가 맞지 않습니다.")
    st.stop()


def use_ai() -> agent.GeminiLLM:
    if st.session_state.ai_calls >= MAX_AI_CALLS:
        raise agent.AgentError("이번 세션의 AI 사용 횟수를 모두 썼습니다.")
    llm = agent.GeminiLLM(secret("GEMINI_API_KEY"))
    st.session_state.ai_calls += 1
    return llm


def blocked_reason(profile: dict) -> str | None:
    if not profile["adult"]:
        return safety.MINOR
    return safety.CONSULT if profile["condition"] else None


def profile_form(store: dict):
    p = store["profile"] or {}
    with st.form("profile"):
        a, b, c = st.columns(3)
        height = a.number_input("키 (cm)", 120.0, 220.0, float(p.get("height", 170)), 0.5)
        weight = b.number_input("현재 체중 (kg)", 30.0, 250.0, float(p.get("weight", 65)), 0.5)
        target = c.number_input("목표 체중 (kg)", 30.0, 250.0, float(p.get("target", 65)), 0.5)
        adult = st.checkbox("만 19세 이상입니다", p.get("adult", False))
        condition = st.radio("질환·부상·임신 등 건강 문제가 있나요?", ["없음", "있음"], horizontal=True,
                             index=None if not p else int(p["condition"]))
        if st.form_submit_button("저장", type="primary"):
            if condition is None:
                st.error("건강 문제 여부를 선택해 주세요.")
            elif target < weight and coach.bmi(height, target) < coach.MIN_BMI:
                lowest = coach.MIN_BMI * (height / 100) ** 2
                st.error(f"목표 체중이 저체중 범위라 설정할 수 없습니다. 이 키에서는 {lowest:.1f}kg 이상으로 정해 주세요. "
                         "더 낮은 체중이 필요하다면 전문가와 상담해 주세요.")
            else:
                store["profile"] = coach.build_profile(height, weight, target, adult, condition == "있음")
                st.rerun()


def add_meal(store, day, meal, items, source):
    store["meals"].append({"id": uuid.uuid4().hex[:8], "date": day, "meal": meal, "source": source, "items": items})
    st.session_state.rev += 1  # 입력 칸을 비운다
    st.rerun()


def meal_input(store: dict, day: str):
    rev = st.session_state.rev
    with st.form("meal"):
        st.subheader("먹은 것")
        meal = st.selectbox("끼니", tools.MEALS)
        text = st.text_area("말하듯이 적어 주세요", key=f"meal_{rev}", max_chars=300, height=100,
                            placeholder="김치찌개에 밥 한 공기, 계란후라이 2개 먹었어")
        submitted = st.form_submit_button("AI로 추정해서 기록", type="primary")
    if submitted and text.strip():
        st.session_state.pop("flash", None)
        try:
            with st.spinner("영양소를 추정하는 중…"):
                items, dropped = coach.estimate_meal(use_ai(), text)
            if items:
                if dropped:
                    st.session_state.flash = f"수치가 이상한 {dropped}개 항목은 빼고 기록했습니다."
                add_meal(store, day, meal, items, "AI 추정")
            st.warning("음식을 찾지 못해 기록하지 않았습니다. 음식 이름을 넣어 다시 적어 주세요.")
        except agent.AgentError as e:
            st.error(f"{e} 기록하지 않았습니다. 아래 '직접 입력'을 이용해 주세요.")
            st.caption("예시(저장되지 않음): \"김치찌개 1인분, 밥 한 공기\" → 약 510kcal, 탄수화물 78g, 단백질 20g, 지방 13g")
    with st.expander("직접 입력"):
        with st.form("manual"):
            meal = st.selectbox("끼니", tools.MEALS, key="manual_meal")
            name = st.text_input("음식", key=f"name_{rev}", max_chars=40)
            cols = st.columns(4)
            values = {k: col.number_input("kcal" if k == "kcal" else f"{coach.MACROS[k]}(g)", 0.0,
                                          float(coach.LIMITS[k]), 0.0, key=f"{k}_{rev}")
                      for col, k in zip(cols, coach.NUTRIENTS)}
            if st.form_submit_button("기록"):
                if name.strip():
                    add_meal(store, day, meal, coach.clean_items([{"name": name, "amount": "", **values}]), "직접 입력")
                st.error("음식 이름을 입력해 주세요.")


def workout_input(store: dict, day: str):
    rev = st.session_state.rev
    with st.form("workout"):
        st.subheader("운동한 것")
        name = st.selectbox("종목", list(tools.EXERCISES["name"]), index=None, key=f"ex_{rev}",
                            accept_new_options=True, placeholder="고르거나 직접 입력")
        a, b = st.columns(2)
        minutes = a.number_input("시간 (분)", 1, 300, 20, key=f"min_{rev}")
        sets = b.number_input("세트 (없으면 0)", 0, 50, 0, key=f"set_{rev}")
        note = st.text_input("강도나 무게 (선택)", key=f"note_{rev}", max_chars=100, placeholder="10kg 덤벨, 숨찰 정도로")
        submitted = st.form_submit_button("AI로 계산해서 기록", type="primary")
    if not submitted:
        return
    if not name or not name.strip():
        st.error("종목을 고르거나 입력해 주세요.")
        return
    st.session_state.pop("flash", None)
    workout = {"id": uuid.uuid4().hex[:8], "date": day, "name": name.strip()[:40], "minutes": minutes, "sets": sets}
    try:
        with st.spinner("소모 칼로리를 계산하는 중…"):
            result = coach.estimate_burn(use_ai(), workout, note, store["profile"]["weight"])
        if result:
            workout.update(result)
        else:
            st.session_state.flash = "AI가 계산한 소모 칼로리가 이상해서 공식으로 계산했습니다."
    except agent.AgentError as e:
        st.session_state.flash = f"{e} 소모 칼로리는 공식으로 계산했습니다."
    store["workouts"].append(workout)
    st.session_state.rev += 1
    st.rerun()


def show_records(store: dict, day: str):
    meals = [m for m in store["meals"] if m["date"] == day]
    workouts = [w for w in store["workouts"] if w["date"] == day]
    if not meals and not workouts:
        st.caption("이 날짜에는 아직 기록이 없습니다.")
    for m in sorted(meals, key=lambda m: tools.MEALS.index(m["meal"])):
        with st.container(border=True):
            left, right = st.columns([6, 1], vertical_alignment="center")
            left.markdown(f"**{m['meal']}** {sum(i['kcal'] for i in m['items']):,.0f}kcal ({m['source']})")
            if right.button("삭제", key=f"del_{m['id']}", width="stretch"):
                store["meals"].remove(m)
                st.rerun()
            st.dataframe(pd.DataFrame(m["items"]).rename(
                columns={"name": "음식", "amount": "양", **{k: f"{v}(g)" for k, v in coach.MACROS.items()}}),
                hide_index=True, width="stretch")
    for w in workouts:
        with st.container(border=True):
            left, right = st.columns([6, 1], vertical_alignment="center")
            left.text(f"{w['name']} {w['minutes']:g}분" + (f", {w['sets']:g}세트" if w["sets"] else "")
                      + f", 약 {coach.burned(w, store['profile']['weight']):.0f}kcal 소모 ({'AI 추정' if 'kcal' in w else '공식 계산'})")
            if w.get("reason"):
                left.caption("AI 근거")
                left.text(w["reason"])
            if right.button("삭제", key=f"del_{w['id']}", width="stretch"):
                store["workouts"].remove(w)
                st.rerun()


def show_feedback(store: dict):
    st.subheader("코치 메모")
    auto_col, button = st.columns([3, 2], vertical_alignment="center")
    auto = auto_col.toggle("기록하면 자동 갱신", True)
    if not store["meals"] and not store["workouts"]:
        st.info("식단이나 운동을 기록하면 AI가 목표와 함께 분석합니다.")
        return
    now, sig, saved = datetime.now(KST), coach.signature(store), store["feedback"]
    stale = not saved or saved["sig"] != sig
    failed = st.session_state.get("feedback_error")
    clicked = button.button("지금 갱신", width="stretch")
    # 같은 데이터로 이미 실패했다면 자동으로 되풀이하지 않는다.
    if clicked or (auto and stale and not (failed and failed["sig"] == sig)):
        try:
            with st.spinner("최근 7일 기록과 목표를 분석하는 중…"):
                result = coach.make_feedback(use_ai(), store, now.date())
            store["feedback"] = {**result, "sig": sig, "at": now.strftime("%m/%d %H:%M")}
            st.session_state.pop("feedback_error", None)
        except agent.AgentError as e:
            st.session_state.feedback_error = {"sig": sig, "message": str(e)}
        st.rerun()
    if failed and failed["sig"] == sig:
        st.warning(f"**예시** {failed['message']} 아래는 미리 써 둔 예시이며 내 기록을 분석한 결과가 아닙니다.")
        saved = json.loads((Path(__file__).parent / "examples" / "feedback.json").read_text(encoding="utf-8"))
    elif not saved:
        return
    else:
        st.caption(f"{saved['at']}에 분석" + (". 이후 기록이 바뀌었으니 '지금 갱신'을 눌러 주세요." if stale else ""))
    with st.container(border=True):
        for key, label in coach.FEEDBACK_KEYS.items():
            st.markdown(f"**{label}**")
            st.text(saved[key])


login()
for key in ("rev", "ai_calls"):
    st.session_state.setdefault(key, 0)

store = storage.sync()

st.title("오늘의 식판")
st.caption("건강한 성인을 위한 일반 정보이며 의료 조언이 아닙니다. 질환·부상·임신 등이 있으면 전문가와 먼저 상담하세요. "
           "기록은 이 브라우저에만 저장되고, 분석할 때 Gemini API로 전송됩니다. 이름 등 개인정보는 적지 마세요.")

if not store["profile"]:
    st.subheader("먼저 내 정보를 입력해 주세요")
    profile_form(store)
    st.stop()

# 자동 갱신으로 화면이 다시 그려져도 남도록, 다음 기록을 할 때 지운다.
if message := st.session_state.get("flash"):
    st.warning(message)

profile = store["profile"]
blocked = blocked_reason(profile)
today_tab, week_tab, analysis_tab, me_tab = st.tabs(["오늘 기록", "주간 칼로리", "AI 분석", "내 정보"])

with me_tab:
    profile_form(store)
    st.markdown(f"목표는 **{profile['goal']}**, 하루 약 **{profile['kcal_target']:,}kcal**, "
                f"현재 BMI {coach.bmi(profile['height'], profile['weight']):.1f}")
    if not blocked:
        ui_week.weight_chart(store, datetime.now(KST).date())
    st.caption(f"이번 세션 AI 사용: {st.session_state.ai_calls}/{MAX_AI_CALLS}회 (식단·운동 추정 + 피드백)")
    with st.expander("모든 기록 삭제"):
        st.caption("공용 PC라면 사용 후 지워 주세요. 되돌릴 수 없습니다.")
        if st.button("이 브라우저의 기록 모두 삭제"):
            st.session_state.store = coach.empty_store()
            st.session_state.pop("analysis", None)
            st.session_state.pop("feedback_error", None)
            st.rerun()

with week_tab:
    if blocked:
        st.error(blocked)
    else:
        ui_week.render(store, datetime.now(KST).date())

with analysis_tab:
    if blocked:
        st.error(blocked)
    else:
        ui_analysis.render(store, datetime.now(KST).date(), secret("GEMINI_API_KEY"))

with today_tab:
    today = datetime.now(KST).date()
    status, memo = st.columns([3, 2], gap="large")
    with status:
        day = st.date_input("날짜", today, max_value=today).isoformat()
        tray.show(store, day)
        meal_col, workout_col = st.columns(2)
        with meal_col:
            meal_input(store, day)
        with workout_col:
            workout_input(store, day)
        st.subheader("이날의 기록")
        show_records(store, day)
    # AI 호출은 오래 걸리므로 나머지 화면을 다 그린 뒤 마지막에 실행한다.
    with memo:
        if blocked:
            st.error(blocked)
        else:
            show_feedback(store)
