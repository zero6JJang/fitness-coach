"""오늘 현황을 급식 식판으로 그린다. 칸은 목표 대비 먹은 비율만큼 아래에서 차오른다."""
import streamlit as st

import coach

WORKOUT_MINUTES = 30  # 운동 칸을 가득 채우는 기준
# 칸 순서: 위 반찬 세 칸, 아래 밥과 국
WELLS = [("protein_g", "단백질", "g", "#9CC3D5"), ("fat_g", "지방", "g", "#E2AE7A"),
         ("workout", "운동", "분", "#9BC795"),
         ("carb_g", "탄수화물", "g", "#F1CB69"), ("kcal", "칼로리", "kcal", "#EDA08C")]

_CSS = """<style>
.tray{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;padding:16px;border-radius:26px;
 background:#D3DADD;border:2px solid #B4BFC4;box-shadow:inset 0 2px 0 #F2F5F6;color:#1F2A30}
.well{position:relative;overflow:hidden;grid-column:span 2;min-height:132px;padding:12px 14px;border-radius:16px;
 background:#F2F5F6;box-shadow:inset 0 3px 6px #9AA8AE99;display:flex;flex-direction:column;justify-content:space-between}
.well.wide{grid-column:span 3;min-height:172px}
.well.kcal{border-radius:86px 86px 86px 86px;padding:20px 34px;text-align:center}
.fill{position:absolute;left:0;right:0;bottom:0;box-shadow:0 -2px 0 #1F2A3040}
.well>span{position:relative}
.well .name{font-weight:600;font-size:1rem}
.well .eaten{font-family:'Do Hyeon',sans-serif;font-size:2rem;line-height:1.1}
.well.wide .eaten{font-size:2.9rem}
.well .left{font-size:.9rem}
.well .over{font-weight:600;text-decoration:underline;text-underline-offset:3px}
@media(max-width:480px){.tray{gap:8px;padding:10px}.well{padding:10px;min-height:112px}
 .well .eaten{font-size:1.5rem}.well.wide .eaten{font-size:2rem}.well .left{font-size:.8rem}.well.kcal{padding:18px 10px}.well>span{font-size:.85rem}.well .name{font-size:.95rem}}
</style>"""


def show(store: dict, day: str):
    workouts = [w for w in store["workouts"] if w["date"] == day]
    minutes, bonus = sum(w["minutes"] for w in workouts), coach.day_bonus(store, day)
    eaten = {**coach.day_totals(store, day), "workout": minutes}
    goal = {**coach.day_targets(store, day), "workout": WORKOUT_MINUTES}
    html = ""
    for key, name, unit, color in WELLS:
        left = goal[key] - eaten[key]
        if key == "workout":
            note = f"약 {bonus:,}kcal 소모" if workouts else "아직 기록 없음"
        elif left >= 0:
            note = f"{left:,.0f}{unit} 남음"
        else:
            note = f'<b class="over">{-left:,.0f}{unit} 초과</b>'
        size = {"carb_g": " wide", "kcal": " wide kcal"}.get(key, "")
        percent = min(eaten[key] / goal[key], 1) * 100
        fill = f'<div class="fill" style="height:{percent:.0f}%;background:{color}"></div>' if percent else ""
        html += (f'<div class="well{size}">{fill}<span class="name">{name}</span>'
                 f'<span><span class="eaten">{eaten[key]:,.0f}</span> / {goal[key]:,}{unit}</span><span class="left">{note}</span></div>')
    st.html(f'{_CSS}<div class="tray">{html}</div>')
    if bonus:
        base = store["profile"]["kcal_target"]
        st.markdown(f"운동으로 쓴 만큼 목표가 늘었습니다. {base:,} + {bonus:,} = **{base + bonus:,}kcal**")
    st.caption("칸이 찬 만큼 목표에 가까워집니다. 운동 칸은 하루 30분 기준입니다. 영양 수치와 목표는 **근사치**이고, 목표 열량과 운동 소모량은 체중과 운동 종류로만 어림했습니다.")
