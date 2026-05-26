from flask import Blueprint, request, jsonify
import sqlite3
import re
from google import genai
from config import GEMINI_API_KEY, DB_PATH

gemini_bp = Blueprint("gemini", __name__)
client = genai.Client(api_key=GEMINI_API_KEY)

# 용도 키워드 → 용도지역 허용 여부 검증용 매핑
# 각 키워드가 어느 용도지역에서 제한되는지 알기 위한 불허 세트
_RESTRICTED_BY_ZONE: dict[str, set[str]] = {
    "공동주택": {"제1종전용주거지역"},
    "아파트": {"제1종전용주거지역"},
    "판매시설": {"제1종전용주거지역", "제2종전용주거지역", "제1종일반주거지역"},
    "숙박": {"제1종전용주거지역", "제2종전용주거지역", "제1종일반주거지역", "제2종일반주거지역", "제3종일반주거지역"},
    "호텔": {"제1종전용주거지역", "제2종전용주거지역", "제1종일반주거지역", "제2종일반주거지역", "제3종일반주거지역"},
    "오피스텔": {"제1종전용주거지역", "제2종전용주거지역"},
    "업무시설": {"제1종전용주거지역", "제2종전용주거지역", "제1종일반주거지역"},
    "공장": {"제1종전용주거지역", "제2종전용주거지역", "제1종일반주거지역", "제2종일반주거지역",
              "제3종일반주거지역", "준주거지역", "근린상업지역", "일반상업지역"},
    "위험물저장처리시설": {"제1종전용주거지역", "제2종전용주거지역", "제1종일반주거지역",
                        "제2종일반주거지역", "제3종일반주거지역", "준주거지역"},
}

# 추천 텍스트에서 용도 키워드 추출
_USE_KEYWORDS = list(_RESTRICTED_BY_ZONE.keys())


def get_zoning_regulation(zone_name: str) -> dict | None:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute(
        "SELECT * FROM zoning_regulations WHERE zone_name LIKE ?",
        (f"%{zone_name}%",)
    )
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None


def _extract_recommended_uses(text: str) -> list[str]:
    """Gemini 출력에서 용도 키워드 추출"""
    found = []
    for kw in _USE_KEYWORDS:
        if kw in text:
            found.append(kw)
    return found


def _validate_uses(recommended_uses: list[str], zone_name: str) -> list[str]:
    """허용되지 않는 추천 용도 목록 반환"""
    blocked = []
    for use in recommended_uses:
        restricted_zones = _RESTRICTED_BY_ZONE.get(use, set())
        for rz in restricted_zones:
            if rz in zone_name:
                blocked.append(use)
                break
    return blocked


def build_prompt(data: dict, goal: str, scores: dict | None = None, address: str = "",
                 zone_assumption: str = "", traffic_assumption: str = "") -> str:
    infra = data.get("infrastructure", {})
    land = data.get("landprice", {})
    hospital = infra.get("hospitals", {})
    zone_name = data.get("landuse", {}).get("zone_name", "알 수 없음")

    use_zone = zone_assumption + "지역" if zone_assumption and zone_assumption != "현재 용도지역 유지" else zone_name
    reg = get_zoning_regulation(use_zone)

    if reg:
        reg_text = f"""
용도지역: {reg['zone_name']}
건폐율 상한: {reg['building_coverage_ratio']}%
용적률 상한: {reg['floor_area_ratio']}%
허용 용도: {reg['allowed_uses']}
제한 사항: {reg.get('restrictions') or '없음'}
"""
    else:
        reg_text = f"용도지역: {use_zone} (규제 데이터 없음)"

    context_text = ""
    if address:
        context_text = f"""
[부지 위치 및 지역 맥락]
주소: {address}
※ 위 주소를 기반으로 다음을 반드시 분석에 포함하세요:
- 이 동네(행정동/법정동)의 지역 정체성과 특성
- 해당 지역의 역사적 맥락과 현재 도시적 위상
- GTX-A 노선 접근성이 지역 개발에 미치는 영향 (해당되는 경우)
- 이 맥락을 고려했을 때 개발 목표의 적합성 평가
"""

    score_text = ""
    if scores:
        score_text = f"""
[부지 종합 점수: {scores.get('total', 0)}/100]
- 교통 접근성: {scores.get('transit', 0)}/25
- 교육 환경: {scores.get('edu', 0)}/20
- 생활 편의: {scores.get('life', 0)}/20
- 자연 환경: {scores.get('nature', 0)}/15
- 토지 개발가치: {scores.get('land', 0)}/20
"""

    assumption_parts = []
    if zone_assumption and zone_assumption != "현재 용도지역 유지":
        assumption_parts.append(
            f"- 용도지역이 {zone_assumption}지역으로 변경된다고 가정하고 분석해줘. "
            f"해당 용도지역의 건폐율·용적률·허용용도를 기준으로 추천해줘."
        )
    if traffic_assumption and traffic_assumption != "없음":
        assumption_parts.append(
            f"- 해당 부지 인근에 {traffic_assumption}이 추가된다고 가정하고 "
            f"접근성 개선 효과를 반영해서 분석해줘."
        )
    assumption_text = ""
    if assumption_parts:
        assumption_text = "\n[가정 시나리오 — 아래 조건을 반드시 반영할 것]\n" + "\n".join(assumption_parts) + "\n"

    prompt = f"""
당신은 도시계획 전문가입니다. 아래 부지 데이터를 분석해 토지이용계획을 추천해주세요.

{context_text}
[용도지역 개발 특성]
- 상업지역(중심/일반/근린): 용적률 최고(800~1000%), 주거+상업+업무 복합개발 가능. 대규모 개발에 유리.
- 준주거지역: 용적률 400%, 주거+상업 복합개발 최적. 중소형 시행사에 가장 현실적인 선택.
- 공업지역(준/일반): 용적률 350%, 주거 개발 불가. 지식산업센터·물류·상업시설로 전환 유리.
- 제3종일반주거: 용적률 300%, 고밀 주거 개발 가능.
- 제2종일반주거: 용적률 250%, 중밀 주거 개발.
- 제1종일반주거: 용적률 150%, 저밀 주거, 높이 제한 있음.
- 자연녹지: 용적률 100%, 개발행위허가 별도 필요. 개발 제약 강함.
- 개발제한구역: 사실상 개발 불가.

[규제 정보]
{reg_text}
{score_text}
[인프라 분석]
- 반경 내 지하철역: {infra.get('subway', {}).get('count', 0)}개
- 반경 내 학교: {infra.get('schools', {}).get('count', 0)}개
- 반경 내 공원: {infra.get('parks', {}).get('count', 0)}개
- 반경 내 병원: {hospital.get('count', 0)}개

[공시지가]
- {land.get('land_price', '정보 없음')}원/㎡ (기준연도: {land.get('year', '-')})

[개발 목표]
{goal}
{assumption_text}
[중요] GTX-A 실제 운행 역: 동탄, 지제, 구성, 수원, 성남, 판교, 양재, 삼성, 수서.
이 외의 역은 GTX-A에 존재하지 않으므로 절대 언급하지 말 것.

위 조건을 바탕으로 다음을 작성해주세요:
1. 부지 종합 평가 (3줄 이내)
2. 추천 토지이용계획 (용도, 규모, 이유)
3. 기대 효과
4. 주의사항 및 보완점

[주의] 추천 용도는 반드시 위 용도지역의 법적 건폐율·용적률 범위 내에서만 제시할 것.
개발 목적(주거/상업/업무)에 따라 적합한 용도가 다를 수 있음을 언급할 것.
"""
    return prompt


@gemini_bp.route("/recommend", methods=["POST"])
def recommend():
    body = request.get_json()
    goal = body.get("goal", "")
    data = body.get("data", {})

    if not goal or not data:
        return jsonify({"error": "goal, data 필요"}), 400

    scores = body.get("scores")
    address = body.get("address", "")
    zone_assumption = body.get("zone_assumption", "현재 용도지역 유지")
    traffic_assumption = body.get("traffic_assumption", "없음")

    actual_zone_name = data.get("landuse", {}).get("zone_name", "")
    validation_zone = (
        zone_assumption + "지역"
        if zone_assumption and zone_assumption != "현재 용도지역 유지"
        else actual_zone_name
    )

    prompt = build_prompt(data, goal, scores, address, zone_assumption, traffic_assumption)

    response = client.models.generate_content(
        model="gemini-2.5-flash-lite",
        contents=prompt
    )

    recommendation_text = response.text

    # 용도 검증 레이어 — 가정 용도지역이 있으면 그 기준으로 검증
    rec_uses = _extract_recommended_uses(recommendation_text)
    blocked = _validate_uses(rec_uses, validation_zone) if validation_zone else []

    result = {
        "recommendation": recommendation_text,
        "zone": data.get("landprice", {}).get("zone", actual_zone_name or "알 수 없음"),
    }

    if blocked:
        result["validation_warning"] = (
            f"⚠️ 법적 검토 필요: 다음 용도는 {validation_zone}에서 제한될 수 있습니다: "
            + ", ".join(blocked)
        )

    return jsonify(result)
