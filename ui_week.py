"""주간 칼로리 탭. 요일별 섭취·소비 열량과 1주일 총 적자를 보여 준다. 계산은 모두 코드가 한다."""
from datetime import date, timedelta

import altair as alt
import pandas as pd
import streamlit as st

import coach

DAYS = "월화수목금토일"
MAX_DAILY_DEFICIT = 1100  # 주 1kg 감량(약 7,700kcal)에 해당하는 하루 평균

_CSS = """<style>
.wk{display:grid;grid-template-columns:auto minmax(60px,1fr) auto auto auto;column-gap:18px;color:#1F2A30;
 font-variant-numeric:tabular-nums}
.wk>div{padding:11px 0;border-bottom:1px solid #C9D2D5;display:flex;align-items:center}
.wk .n{justify-content:flex-end;text-align:right}.wk .h{font-size:.85rem;color:#56646B}.wk .off{color:#56646B}
.wk .d{font-weight:600;gap:8px}.wk small{font-weight:400;color:#56646B}
.wk .t{position:relative;display:block;width:100%;height:18px}
.wk .b{position:absolute;left:0;top:2px;height:14px;background:#EDA08C;border-radius:0 4px 4px 0}
.wk .m{position:absolute;top:-3px;height:24px;width:3px;background:#1F2A30}
.wk .sum{font-weight:600;border-bottom:0}
.lg{display:flex;gap:20px;font-size:.85rem;color:#56646B;margin-bottom:6px}
.lg i{display:inline-block;margin-right:6px;vertical-align:middle}
@media(max-width:480px){.wk{column-gap:9px;font-size:.8rem;grid-template-columns:auto minmax(34px,1fr) auto auto auto}
 .wk small{display:block}.wk .d{display:block}}
</style>"""


def gap(value: float) -> str:
    return f"{value:,.0f} 적자" if value > 0 else f"{-value:,.0f} 초과" if value < 0 else "0"


def table(week: dict, today: date) -> str:
    rows = week["days"]
    top = max([1, *(r["eaten"] for r in rows), *(r["spent"] for r in rows if r["logged"])]) * 1.03
    html = "".join(f'<div class="h{c}">{t}</div>' for t, c in
                   [("요일", ""), ("", ""), ("섭취", " n"), ("소비", " n"), ("차이", " n")])
    for r in rows:
        d = r["date"]
        html += (f'<div class="d">{DAYS[d.weekday()]}<small>{d.month}/{d.day}{" 오늘" if d == today else ""}</small></div>')
        if r["logged"]:
            tip = f"섭취 {r['eaten']:,.0f}, 소비 {r['spent']:,.0f} (운동 {r['exercise']:,.0f} 포함)"
            html += (f'<div title="{tip}"><span class="t"><span class="b" style="width:{r["eaten"] / top * 100:.1f}%"></span>'
                     f'<span class="m" style="left:{r["spent"] / top * 100:.1f}%"></span></span></div>'
                     f'<div class="n">{r["eaten"]:,.0f}</div><div class="n">{r["spent"]:,.0f}</div>'
                     f'<div class="n">{gap(r["deficit"])}</div>')
        else:
            note = "" if d > today else f"식단 기록 없음 (운동 {r['exercise']:,.0f})" if r["exercise"] else "식단 기록 없음"
            html += f'<div class="off">{note}</div>' + '<div class="n off">-</div>' * 3
    html += (f'<div class="sum">합계</div><div class="sum"></div><div class="n sum">{week["eaten"]:,.0f}</div>'
             f'<div class="n sum">{week["spent"]:,.0f}</div><div class="n sum">{gap(week["deficit"])}</div>')
    return (f'{_CSS}<div class="lg"><span><i style="width:18px;height:10px;background:#EDA08C"></i>섭취</span>'
            f'<span><i style="width:3px;height:16px;background:#1F2A30"></i>소비</span><span>단위 kcal</span></div>'
            f'<div class="wk">{html}</div>')


def weights(store: dict, monday: date, today: date):
    st.subheader("몸무게")
    saved = store["weights"]
    dates = [monday + timedelta(days=i) for i in range(7)]
    with st.form("weights"):
        typed = {}
        for col, d in zip(st.columns(7), dates):
            old = saved.get(d.isoformat())
            key = f"kg_{d}_{old}"
            st.session_state.setdefault(key, old)  # value로 넘기면 칸을 비워도 이전 값으로 되돌아간다
            typed[d.isoformat()] = col.number_input(
                f"{DAYS[d.weekday()]} {d.month}/{d.day}", *coach.WEIGHT_RANGE, None, 0.1, format="%.1f",
                key=key, placeholder="kg", disabled=d > today)
        if st.form_submit_button("몸무게 저장", type="primary"):
            for d, kg in typed.items():
                if kg is None:
                    saved.pop(d, None)
                else:
                    saved[d] = round(kg, 1)
            st.rerun()
    average, before = coach.week_weight(store, monday), coach.week_weight(store, monday - timedelta(weeks=1))
    if average is None:
        st.caption("잰 날만 적으면 됩니다. 비워 둔 날은 평균에서 뺍니다.")
        return
    count = sum(d.isoformat() in saved for d in dates)
    a, b = st.columns(2)
    a.metric(f"평균 몸무게 ({count}일)", f"{average:.1f}kg", border=True)
    b.metric("전주 평균과 차이", "전주 기록 없음" if before is None else f"{round(average, 1) - round(before, 1):+.1f}kg", border=True)
    st.caption("몸무게는 수분과 식사 때문에 하루에도 오르내리므로 평균으로 보는 것이 좋습니다. "
               "여기에 적어도 목표 열량은 바뀌지 않습니다. 바꾸려면 '내 정보'의 현재 체중을 고쳐 주세요.")


def weight_chart(store: dict, today: date):
    """내 정보 탭의 몸무게 그래프."""
    st.subheader("몸무게 그래프")
    if not store["weights"]:
        st.info("'주간 칼로리' 탭에서 요일별 몸무게를 적으면 여기에 그래프로 나옵니다.")
        return
    weeks = {"이번 주": 1, "최근 4주": 4}[st.radio("기간", ["이번 주", "최근 4주"], horizontal=True)]
    start = today - timedelta(days=today.weekday(), weeks=weeks - 1)
    dates = [start + timedelta(days=i) for i in range(7 * weeks)]
    names = [f"{DAYS[d.weekday()]} {d.month}/{d.day}" for d in dates]
    data = pd.DataFrame([{"날짜": n, "몸무게": store["weights"][d.isoformat()]}
                         for d, n in zip(dates, names) if d.isoformat() in store["weights"]])
    if data.empty:
        st.info("이 기간에는 몸무게 기록이 없습니다.")
        return
    low, high = data["몸무게"].min(), data["몸무게"].max()
    base = alt.Chart(data).encode(
        x=alt.X("날짜:N", sort=None, scale=alt.Scale(domain=names),
                axis=alt.Axis(title=None, labelAngle=0, values=names if weeks == 1 else names[::7],
                              labelOverlap=False, ticks=False,
                              labelExpr="slice(datum.label, 0, 1)" if weeks == 1 else "datum.label")),
        y=alt.Y("몸무게:Q", scale=alt.Scale(domain=[low - 0.5, high + 0.5], nice=False),
                axis=alt.Axis(title="kg", format=".1f", tickCount=5, titleAngle=0, domain=False)),
        tooltip=["날짜:N", alt.Tooltip("몸무게:Q", format=".1f", title="몸무게(kg)")])
    chart = base.mark_line(strokeWidth=2, color="#2F6B45") + base.mark_point(
        size=80, filled=True, opacity=1, color="#2F6B45", stroke="#F7F9F9", strokeWidth=2)
    # 내려가는 선과 겹치지 않도록 마지막 값이 줄었으면 점 아래에 적는다.
    falling = weeks > 1 and len(data) > 1 and data["몸무게"].iloc[-1] < data["몸무게"].iloc[-2]
    # 점이 많으면 숫자가 겹치므로 4주 그래프에는 마지막 값만 적는다.
    chart += (base if weeks == 1 else base.transform_filter(alt.datum["날짜"] == data["날짜"].iloc[-1])).mark_text(
        dy=16 if falling else -14, fontSize=13, color="#1F2A30").encode(text=alt.Text("몸무게:Q", format=".1f"))
    st.altair_chart(chart.properties(height=280), width="stretch")
    last, target = data["몸무게"].iloc[-1], store["profile"]["target"]
    st.caption(f"마지막 기록 {last:.1f}kg, 목표 {target:.1f}kg. 재지 않은 날은 건너뛰고 선을 이었습니다. "
               "변화가 잘 보이도록 세로축은 0에서 시작하지 않습니다.")


def render(store: dict, today: date):
    this_monday = today - timedelta(days=today.weekday())
    mondays = [this_monday - timedelta(weeks=i) for i in range(8)]
    names = {0: "이번 주", 1: "지난주"}

    def label(i):
        a, b = mondays[i], mondays[i] + timedelta(days=6)
        return f"{names.get(i, f'{i}주 전')} ({a.month}/{a.day}~{b.month}/{b.day})"

    pick = st.selectbox("주", range(8), format_func=label, width=280)
    week = coach.week_summary(store, mondays[pick])
    n = week["logged_days"]
    if not n:
        st.info("이 주에는 식단 기록이 없습니다. '오늘 기록'에서 먹은 것을 적으면 여기에 모입니다.")
    else:
        a, b, c = st.columns(3)
        a.metric("총 섭취", f"{week['eaten']:,.0f}kcal", border=True)
        b.metric("총 소비 (운동 포함)", f"{week['spent']:,.0f}kcal", border=True)
        c.metric("총 칼로리 적자" if week["deficit"] >= 0 else "총 칼로리 초과",
                 f"{abs(week['deficit']):,.0f}kcal", border=True)
        notes = [f"식단을 기록한 {n}일만 합쳤습니다."]
        if any(r["date"] == today and r["logged"] for r in week["days"]):
            notes.append("오늘은 아직 끝나지 않아 적자가 실제보다 크게 보일 수 있습니다.")
        st.markdown(" ".join(notes))
        done = [r["deficit"] for r in week["days"] if r["logged"] and r["date"] < today]
        if done and sum(done) / len(done) > MAX_DAILY_DEFICIT:
            st.warning("하루 평균 적자가 큽니다. 빠뜨린 식단 기록이 없는지 확인해 보세요. 실제로 이만큼 적게 드셨다면 "
                       "주 1kg보다 빠른 감량이라 권하지 않습니다. 식사량을 늘리고, 필요하면 전문가와 상담하세요.")
    st.html(table(week, today))
    st.caption(f"적자 = 소비 - 섭취. 소비는 현재 체중 x {coach.KCAL_PER_KG}kcal에 운동 소모를 더한 **근사치**이며 "
               "나이·성별·활동량은 반영하지 않습니다.")
    weights(store, mondays[pick], today)
