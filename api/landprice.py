from flask import Blueprint, request, jsonify
import requests
from database.models import get_connection
import os

landprice_bp = Blueprint("landprice", __name__)

KAKAO_API_KEY = os.getenv("KAKAO_API_KEY")

def _kakao_region(lat, lng):
    """카카오 역지오코딩 → (10자리 법정동코드, 동/리명) 튜플"""
    url = "https://dapi.kakao.com/v2/local/geo/coord2regioncode.json"
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    params = {"x": lng, "y": lat, "input_coord": "WGS84"}
    try:
        res = requests.get(url, headers=headers, params=params, timeout=5).json()
    except Exception:
        return None, None

    for doc in res.get("documents", []):
        if doc.get("region_type") == "B":
            code = doc["code"]
            # 리(里) 단위가 있으면 우선, 없으면 동/면 이름 사용
            dong = doc.get("region_4depth_name") or doc.get("region_3depth_name", "")
            return code, dong.strip()
    return None, None

@landprice_bp.route("/landprice")
def get_landprice():
    try:
        lat = float(request.args.get("lat"))
        lng = float(request.args.get("lng"))
    except (TypeError, ValueError):
        return jsonify({"error": "lat, lng 파라미터 필요"}), 400

    bjd_code, dong_name = _kakao_region(lat, lng)
    if not bjd_code:
        return jsonify({"land_price": None})

    conn = get_connection()

    avg_price = None

    # 1차: 법정동명 LIKE 검색 (경기도 — address 컬럼 보유)
    if dong_name:
        row = conn.execute("""
            SELECT AVG(land_price) AS avg_price, COUNT(*) AS cnt
            FROM land_prices
            WHERE address LIKE ?
        """, (f"%{dong_name}%",)).fetchone()
        if row and row["cnt"] and row["cnt"] > 0:
            avg_price = int(row["avg_price"])

    # 2차: 동일 법정동 PNU 10자리 정확 매칭 (서울 기본 경로)
    if avg_price is None:
        row = conn.execute("""
            SELECT AVG(land_price) AS avg_price
            FROM land_prices
            WHERE pnu LIKE ?
        """, (bjd_code + "%",)).fetchone()
        if row and row["avg_price"]:
            avg_price = int(row["avg_price"])

    # 3차: 시군구 단위 PNU 5자리 확대 검색 (CSV 미등재 동 대응)
    if avg_price is None and len(bjd_code) >= 5:
        row = conn.execute("""
            SELECT AVG(land_price) AS avg_price
            FROM land_prices
            WHERE pnu LIKE ?
        """, (bjd_code[:5] + "%",)).fetchone()
        if row and row["avg_price"]:
            avg_price = int(row["avg_price"])

    conn.close()
    return jsonify({"land_price": avg_price})
