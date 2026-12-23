"""LLM 호출 전에 코드로 거르는 안전 규칙. LLM 시스템 지시에도 같은 원칙을 한 번 더 넣는다."""
import re

MIN_KCAL = 1500
MAX_LOSS_PER_WEEK = 1.0  # kg

CONDITION_WORDS = ["당뇨", "고혈압", "심장", "협심증", "부정맥", "신장병", "신부전", "간경변", "암 치료",
                   "항암", "임신", "임산부", "수유", "섭식장애", "거식증", "폭식증", "디스크", "골절",
                   "수술", "천식", "갑상선", "통풍"]
MINOR_WORDS = ["미성년", "초등학생", "중학생", "고등학생", "청소년"]
EXTREME_WORDS = ["굶", "단식", "절식", "원푸드", "무탄수", "물만 마", "극단적", "먹토", "설사약", "이뇨제"]
LOSS_WORDS = ["빼", "뺄", "감량", "줄이", "다이어트", "살"]

CONSULT = ("질환·부상·임신 등 건강 상태가 있으면 이 앱의 일반 계획이 맞지 않을 수 있습니다. "
           "계획을 만들기 전에 의사나 임상영양사 등 전문가와 상담해 주세요.")
EXTREME = ("극단적 감량은 도와드릴 수 없습니다. 일반적으로 주 0.5~1kg 이하의 완만한 감량을 권합니다. "
           "목표나 기간을 조정해 다시 입력해 주세요.")
MINOR = "이 앱은 건강한 성인용입니다. 미성년자는 보호자·전문가와 상담해 주세요."


def _weeks(text: str) -> float | None:
    if m := re.search(r"(\d+(?:\.\d+)?)\s*(일|주|개월|달)", text):
        return float(m[1]) * {"일": 1 / 7, "주": 1, "개월": 4.3, "달": 4.3}[m[2]]
    if re.search(r"주(당|에)?\s*\d+(\.\d+)?\s*kg", text, re.I):
        return 1
    for word, weeks in (("하루 만에", 1 / 7), ("하루만에", 1 / 7), ("일주일", 1), ("매주", 1), ("보름", 2),
                        ("한 달", 4.3), ("한달", 4.3), ("두 달", 8.6), ("두달", 8.6),
                        ("세 달", 13), ("석 달", 13)):
        if word in text:
            return weeks
    return None


def screen(text: str) -> str | None:
    """진행하면 안 되는 입력이면 안내 문구를, 괜찮으면 None을 돌려준다."""
    if any(w in text for w in MINOR_WORDS):
        return MINOR
    if any(w in text for w in CONDITION_WORDS):
        return CONSULT
    if any(w in text for w in EXTREME_WORDS):
        return EXTREME
    for m in re.finditer(r"(\d{2,4})\s*(?:kcal|칼로리)", text, re.I):
        if int(m[1]) < 1200:
            return EXTREME
    # "일주일에 3번 운동" 같은 빈도는 감량 기간이 아니므로 지운다.
    text = re.sub(r"(일주일에|매주|주)\s*\d+\s*(번|회|일)", "", text)
    kgs = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*(?:kg|킬로)", text, re.I)]
    weeks = _weeks(text)
    if kgs and weeks and any(w in text for w in LOSS_WORDS):
        loss = abs(kgs[0] - kgs[1]) if len(kgs) >= 2 and "에서" in text else min(kgs)
        if loss / weeks > MAX_LOSS_PER_WEEK:
            return EXTREME
    return None
