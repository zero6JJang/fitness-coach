"""가상 사용자 10명으로 검사·수정 단계 유무에 따른 조건 준수율을 비교한다.

실행: py eval.py   (.streamlit/secrets.toml의 GEMINI_API_KEY 사용)
- '수정 없음'은 첫 제출안을 그대로 쓰고(max_revisions=0), '수정 있음'은 최대 3회 고친다. 두 조건은 따로 실행한다.
- 실행마다 results/runs/에 바로 저장한다. 중간에 멈춰도 다시 실행하면 남은 것만 이어서 한다.
- 실제로 성공한 실행만 집계한다. 실패는 표에 채워 넣지 않고 실패 수로만 알린다.
"""
import argparse
import json
import os
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pandas as pd

import agent
import tools

ARMS = {"수정 없음": 0, "수정 있음": agent.MAX_REVISIONS}
KINDS = ["시간 초과", "장비", "제외 음식", "영양 균형", "운동 부족", "형식"]


def user(name, goal, kcal, minutes, equipment, excluded):
    return {"name": name, "goal": goal, "detail": "", "kcal_target": kcal,
            "minutes": dict(zip(tools.DAYS, minutes)), "equipment": equipment, "excluded": excluded}


USERS = [
    user("U01 직장인", "건강 유지", 2000, [30, 0, 30, 0, 30, 60, 0], [], []),
    user("U02 유제품 제외", "체중 감량", 1700, [20, 20, 20, 20, 20, 40, 40], ["덤벨"], ["우유"]),
    user("U03 채식 위주", "건강 유지", 1900, [30, 30, 0, 30, 30, 0, 60], ["저항밴드"],
         ["소고기", "돼지고기", "닭고기", "생선", "젓갈"]),
    user("U04 근육 증가", "체중 증가", 2700, [60, 60, 0, 60, 60, 90, 0], ["덤벨", "케틀벨"], []),
    user("U05 견과류 제외", "체중 유지", 2100, [15, 15, 15, 15, 15, 30, 30], [], ["견과류"]),
    user("U06 밀 제외", "체중 감량", 1600, [0, 40, 0, 40, 0, 60, 60], ["실내자전거"], ["밀"]),
    user("U07 주말만", "체력 향상", 2200, [0, 0, 0, 0, 0, 90, 90], ["러닝머신"], ["돼지고기"]),
    user("U08 짧은 시간", "건강 유지", 1800, [10, 10, 10, 10, 10, 10, 10], [], ["계란"]),
    user("U09 제외 많음", "체중 감량", 1800, [30, 0, 45, 0, 30, 0, 60], ["줄넘기"], ["우유", "계란", "견과류"]),
    user("U10 해산물 제외", "체중 증가", 2500, [45, 45, 45, 0, 45, 60, 0], ["덤벨", "저항밴드"],
         ["생선", "새우", "오징어", "젓갈"]),
]


def api_key() -> str:
    path = Path(__file__).parent / ".streamlit" / "secrets.toml"
    if path.exists():
        return tomllib.loads(path.read_text(encoding="utf-8-sig")).get("GEMINI_API_KEY", "")
    return os.environ.get("GEMINI_API_KEY", "")


def run_one(llm, profile, arm, path):
    try:
        final = list(agent.create_plan(llm, profile, max_revisions=ARMS[arm]))[-1]
    except agent.AgentError as e:
        return f"실패 {profile['name']} / {arm}: {e}"
    if final["type"] != "final":
        return f"실패 {profile['name']} / {arm}: 모델이 거절함"
    path.write_text(json.dumps({"user": profile["name"], "arm": arm, "model": agent.MODEL,
                                "at": datetime.now().isoformat(timespec="seconds"), "revisions": final["revisions"],
                                "violations": final["check"]["violations"], "plan": final["plan"]},
                               ensure_ascii=False, indent=1), encoding="utf-8")
    return f"완료 {profile['name']} / {arm}: 위반 {len(final['check']['violations'])}건, 수정 {final['revisions']}회"


def summarize(runs: list[dict], out: Path) -> pd.DataFrame:
    rows = [{"사용자": r["user"], "조건": r["arm"], "통과": not r["violations"], "위반 수": len(r["violations"]),
             "수정 횟수": r["revisions"], **{k: sum(v["kind"] == k for v in r["violations"]) for k in KINDS}}
            for r in runs]
    detail = pd.DataFrame(rows).sort_values(["사용자", "조건"])
    # 공정하게 비교하려고 두 조건이 모두 성공한 사용자만 집계한다.
    both = detail.groupby("사용자")["조건"].nunique()
    paired = detail[detail["사용자"].isin(both[both == len(ARMS)].index)]
    detail.to_csv(out / "eval_detail.csv", index=False, encoding="utf-8-sig")
    if paired.empty:
        return pd.DataFrame()
    g = paired.groupby("조건")
    summary = pd.DataFrame({"사용자 수": g.size(), "모든 조건 준수율(%)": g["통과"].mean() * 100,
                            "평균 위반 수": g["위반 수"].mean(), "평균 수정 횟수": g["수정 횟수"].mean(),
                            **{f"{k} 준수율(%)": g[k].apply(lambda s: (s == 0).mean() * 100) for k in KINDS}})
    summary = summary.reindex(list(ARMS)).round(1)
    summary.to_csv(out / "eval_summary.csv", encoding="utf-8-sig")
    return summary


def draw(summary: pd.DataFrame, out: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.family"] = ["Malgun Gothic", "AppleGothic", "NanumGothic", "WenQuanYi Zen Hei", "sans-serif"]
    plt.rcParams["axes.unicode_minus"] = False
    cols = ["모든 조건 준수율(%)"] + [f"{k} 준수율(%)" for k in KINDS]
    labels = ["모든 조건"] + KINDS
    fig, ax = plt.subplots(figsize=(9, 5.6), dpi=160)
    for offset, (arm, color) in zip((-0.19, 0.19), zip(ARMS, ("#257de0", "#f47230"))):
        ys = [i + offset for i in range(len(cols))]
        values = [summary.loc[arm, c] for c in cols]
        ax.barh(ys, values, height=0.34, color=color, label=arm)
        for y, v in zip(ys, values):
            ax.text(v + 1, y, f"{v:.0f}%", va="center", fontsize=9, color="#333333")
    ax.set_yticks(range(len(labels)), labels)
    ax.invert_yaxis()
    ax.set_xlim(0, 110)
    ax.set_xticks(range(0, 101, 25), [f"{x}%" for x in range(0, 101, 25)])
    ax.grid(axis="x", color="#E3E6E8", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.set_title(f"검사·수정 단계에 따른 조건 준수율 (가상 사용자 {int(summary['사용자 수'].iloc[0])}명)", loc="left", pad=34)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncols=2, frameon=False)
    fig.tight_layout()
    fig.savefig(out / "eval.png")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=2, help="동시 실행 수. 429 오류가 많으면 1로")
    parser.add_argument("--limit", type=int, default=len(USERS), help="앞에서부터 몇 명만 실행할지")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "results")
    args = parser.parse_args()
    runs_dir = args.out / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)

    jobs = [(p, arm, runs_dir / f"{p['name'][:3]}_{ARMS[arm]}.json") for p in USERS[:args.limit] for arm in ARMS]
    todo = [j for j in jobs if not j[2].exists()]
    print(f"전체 {len(jobs)}회 중 {len(todo)}회 실행", flush=True)
    if todo:
        try:
            llm = agent.GeminiLLM(api_key())
        except agent.AgentError as e:
            sys.exit(str(e))
        with ThreadPoolExecutor(args.workers) as pool:
            for line in pool.map(lambda j: run_one(llm, *j), todo):
                print(line, flush=True)
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(runs_dir.glob("*.json"))]
    summary = summarize(runs, args.out) if runs else pd.DataFrame()
    if summary.empty:
        sys.exit("두 조건이 모두 성공한 사용자가 없어 표와 그래프를 만들지 않았습니다.")
    draw(summary, args.out)
    missing = len(jobs) - sum(j[2].exists() for j in jobs)
    print(summary.T.to_string())
    print(f"저장: {args.out}" + (f" (실패 {missing}회, 다시 실행하면 이어서 합니다)" if missing else ""))


if __name__ == "__main__":
    main()
