# 오늘의 식판: 운동·식단 코치 에이전트

식단과 운동을 말하듯이 기록하면 AI가 영양을 추정하고 피드백을 줍니다. '주간 칼로리' 탭에서는 요일별 섭취·소비 열량과 1주일 총 적자를 보여 줍니다.

> 건강한 성인을 위한 일반 정보이며 의료 조언이 아닙니다. 모든 영양 수치와 운동 소모량은 근사치입니다.

## 기능
- **기록:** 자연어 식단 입력, 음식별 열량·탄단지 추정, 운동 종목·시간·세트 기록, 운동 소모 열량 AI 추정(실패하면 MET 공식)
- **오늘 현황:** 목표 대비 섭취량을 식판으로 표시하고, 운동으로 쓴 만큼 그날 목표를 늘림
- **코치 메모:** 최근 7일 기록과 목표를 분석하고, 기록이 바뀌면 자동 갱신
- **주간 칼로리:** 요일별 섭취·소비와 1주일 총 적자. 식단 기록이 없는 날은 합계에서 제외. 요일별 몸무게와 주간 평균(내 정보 탭에 그래프)

## 1주 계획 에이전트 (현재 화면에서는 뺌)
계획을 만들고 검사하고 고치는 코드입니다. 앱 화면에는 연결되어 있지 않고 `eval.py`가 사용합니다.
```mermaid
flowchart LR
  U[사용자 조건] --> L[Gemini]
  L -->|검색| T[search_food / search_exercise]
  T --> L
  L -->|계획 제출| C[check_plan 코드 검사]
  C -->|위반, 최대 3회| L
  C -->|통과 또는 횟수 소진| R[계획과 남은 위반 표시]
```

| 파일 | 역할 |
|---|---|
| `app.py`, `tray.py`, `ui_week.py` | 화면 |
| `ui_plan.py` | 1주 계획 화면(현재 연결하지 않음) |
| `agent.py` | Gemini 호출과 에이전트 루프 |
| `tools.py` | 도구 3개. `check_plan`은 LLM 없이 동작 |
| `coach.py` | 목표 계산, 식단 추정, 피드백 |
| `safety.py` | 극단적 감량, 질환, 미성년자 입력 차단 |
| `storage.py` | 브라우저 LocalStorage 저장 |
| `eval.py` | 검사·수정 단계 유무 비교 |

## 실행
Python 3.11 이상이 필요합니다.
```bash
pip install -r requirements.txt
```
`secrets.toml.example`을 `.streamlit/secrets.toml`로 복사해 `GEMINI_API_KEY`와 `APP_PASSWORD`를 채운 뒤 실행합니다.
```bash
streamlit run app.py
```

## 배포 (Streamlit Community Cloud)
1. https://share.streamlit.io 에서 이 저장소를 선택하고 Main file을 `app.py`로 지정
2. Advanced settings에서 Python 3.13을 고르고, Secrets에 `secrets.toml` 내용을 붙여 넣기
3. Deploy

## 테스트와 평가
```bash
pip install -r requirements-dev.txt
```
```bash
python -m pytest -q
```
```bash
python eval.py
```
평가는 가상 사용자 10명에게 '수정 없음'(첫 제출안)과 '수정 있음'(최대 3회)을 따로 실행합니다. 실제로 성공한 결과만 `results/`에 표와 그래프로 저장합니다.

**평가 결과: 아직 실행 전입니다.**

## 한계
- 준수율을 에이전트가 수정에 쓰는 것과 같은 `check_plan`으로 잽니다. 규칙을 지켰는지를 볼 뿐, 계획이 실제로 건강에 좋은지는 평가하지 않습니다.
- 가상 사용자 10명, 조건별 1회 실행이라 우연의 영향이 있습니다.
- 주간 적자의 소비 열량은 `현재 체중 x 30kcal + 운동 소모`로 어림하며, 지난주도 지금 체중으로 계산합니다.
- 목표 열량은 `체중 x 30kcal`(감량 -400, 증량 +300)이며 나이·성별·활동량을 반영하지 않습니다.
- 실행 횟수 제한은 세션 단위라 새로고침하면 초기화됩니다.
- 기록은 브라우저별로 저장되고, 추정과 분석을 할 때 Gemini API로 전송됩니다.
