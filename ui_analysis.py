"""AI 분석 탭: 기록 분석 에이전트의 진행 과정과 조정안."""
from datetime import date

import pandas as pd
import streamlit as st

import agent
import analyst
import coach

MAX_RUNS = 5  # 세션당 분석 횟수
LABELS = {"get_calories": "칼로리 기록 조회", "get_workouts": "운동 기록 조회", "get_weight": "몸무게 기록 조회"}


def fmt(value) -> str:
    return f"{value:,}" if coach._number(value) else "없음"


def show_event(e: dict):
    if e["type"] == "tool":
        st.markdown(f"**{LABELS[e['name']]}** `{e['name']}` 기록 {e['count']}개")
        st.caption(", ".join(f"{k} {'기록 부족' if v is None else fmt(v)}" for k, v in e["metrics"].items()))
    elif e["type"] == "check":
        p, n = e["proposal"], e["attempt"]
        st.markdown(f"**{'AI의 첫 제안' if n == 1 else f'AI가 고친 제안 {n - 1}'}** `check_proposal` "
                    f"하루 {fmt(p.get('daily_kcal'))}kcal, 운동 주 {fmt(p.get('workout_days'))}일 {fmt(p.get('workout_minutes'))}분")
        if n > 1 and p.get("change_note"):
            st.text(f"고친 점: {p['change_note']}")
        if e["passed"]:
            st.markdown(":green[**검사 통과**]")
        else:
            st.markdown(f":red[**검사에서 {len(e['violations'])}건 걸림**]" +
                        (" → AI에게 이유를 돌려주고 다시 고치게 함" if n <= analyst.MAX_REVISIONS else ""))
            show_violations(e["violations"])


def show_violations(violations: list[dict]):
    st.table(pd.DataFrame(violations).rename(columns={"kind": "종류", "message": "이유"}).set_index("종류"))


def show_result(r: dict, store: dict):
    final, profile = r["events"][-1], r["profile"]
    if r["example"]:
        st.warning(f"**예시** {r['error']} 아래는 지어낸 기록에 미리 써 둔 답이며 AI 실행 결과가 아닙니다. "
                   "검사 결과만 실제 검사 코드로 계산했습니다.")
    elif r["sample"]:
        st.warning("**예시 기록** 지어낸 2주 기록을 AI가 실제로 분석한 결과입니다. 내 기록이 아닙니다.")
    with st.expander("AI가 분석하고 고친 과정", expanded=True):
        for e in r["events"]:
            show_event(e)

    p, passed = final["proposal"], final["check"]["passed"]
    if passed:
        st.success(f"검사를 통과한 조정안입니다. (스스로 고친 횟수 {final['revisions']}회)")
    else:
        st.error(f"{final['revisions']}회 고친 뒤에도 {len(final['check']['violations'])}건이 남아 적용할 수 없습니다.")
        show_violations(final["check"]["violations"])
        return
    st.subheader("분석 결과")
    st.text(p["diagnosis"])
    a, b, c = st.columns(3)
    a.metric("하루 섭취 목표", f"{p['daily_kcal']:,.0f}kcal", f"{p['daily_kcal'] - profile['kcal_target']:+,.0f}kcal",
             delta_color="off", border=True)
    b.metric("다음 주 운동", f"{p['workout_minutes']:g}분", f"최근 7일 {r['done']:g}분", delta_color="off",
             delta_arrow="off", border=True)
    c.metric("운동하는 날", f"주 {p['workout_days']:g}일", border=True)
    st.markdown("**다음 주에 할 일**")
    for action in p["actions"]:
        st.text(f"· {action}")
    st.caption("숫자는 코드가 검사했지만 설명 문장은 AI가 쓴 것입니다. 열량은 근사치이며 의료 조언이 아닙니다.")

    if r["example"] or r["sample"]:
        return
    if r["applied"]:
        st.info(f"하루 섭취 목표를 {profile['kcal_target']:,}kcal에서 {store['profile']['kcal_target']:,}kcal로 바꿨습니다. "
                "'내 정보'를 다시 저장하면 기본 계산값으로 돌아갑니다.")
    elif r["profile"] != store["profile"]:
        st.caption("분석한 뒤 내 정보가 바뀌었습니다. 적용하려면 다시 분석해 주세요.")
    elif p["daily_kcal"] != profile["kcal_target"] and st.button("이 섭취 목표를 내 목표로 적용", type="primary"):
        store["profile"] = coach.with_custom_kcal(store["profile"], p["daily_kcal"])
        r["applied"] = True
        st.rerun()


def render(store: dict, today: date, api_key: str):
    st.session_state.setdefault("analysis_runs", 0)
    left = MAX_RUNS - st.session_state.analysis_runs
    st.caption("AI가 칼로리, 운동, 몸무게 기록을 직접 조회해 다음 주 조정안을 냅니다. 검사 코드가 근거 숫자와 안전 기준을 "
               f"확인하고, 걸리면 AI가 최대 {analyst.MAX_REVISIONS}회 스스로 고칩니다. 남은 실행 횟수 {left}/{MAX_RUNS}")
    logged = len(analyst.get_calories(store, today)["기록"])
    a, b, _ = st.columns([1, 1, 2])
    mine = a.button("내 기록 분석하기", type="primary", width="stretch", disabled=left <= 0 or logged < analyst.MIN_MEAL_DAYS)
    sample = b.button("예시 기록으로 해 보기", width="stretch", disabled=left <= 0)
    if logged < analyst.MIN_MEAL_DAYS:
        st.info(f"내 기록을 분석하려면 어제까지 최근 2주 동안 식단 기록이 {analyst.MIN_MEAL_DAYS}일 이상 필요합니다. (지금 {logged}일) "
                "'오늘 기록'에서 날짜를 바꿔 적을 수 있습니다.")

    if mine or sample:
        st.session_state.analysis_runs += 1
        data = analyst.sample_store(today) if sample else store
        result = {"example": False, "sample": sample, "applied": False, "events": []}
        with st.status("AI가 기록을 분석하는 중입니다…", expanded=True) as status:
            try:
                llm = agent.GeminiLLM(api_key, analyst.SYSTEM, analyst.TOOLS)
                for e in analyst.run(llm, data, today):
                    result["events"].append(e)
                    show_event(e)
                status.update(label="완료", state="complete")
            except agent.AgentError as err:
                status.update(label="AI 호출 실패", state="error")
                data = analyst.sample_store(today)
                result.update(example=True, error=str(err), events=analyst.example_events(today))
        result.update(profile=dict(data["profile"]), done=analyst.metrics(data, today)[analyst.WORKOUT])
        st.session_state.analysis = result
        st.rerun()

    if result := st.session_state.get("analysis"):
        show_result(result, store)
