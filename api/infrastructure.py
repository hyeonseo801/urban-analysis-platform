from flask import Blueprint, request, jsonify
import sqlite3
import math
import requests
from config import DB_PATH, RADIUS_PRIMARY, RADIUS_SECONDARY, RADIUS_TERTIARY, KAKAO_API_KEY

infra_bp = Blueprint("infrastructure", __name__)

def haversine(lat1, lng1, lat2, lng2):
    R = 6371000  # 지구 반지름 (미터)
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return 2 * R * math.asin(math.sqrt(a))

def query_nearby(conn, table, lat, lng, radius):
    cursor = conn.cursor()
    cursor.execute(f"SELECT *, lat, lng FROM {table}")
    rows = cursor.fetchall()
    nearby = []
    for row in rows:
        dist = haversine(lat, lng, row["lat"], row["lng"])
        if dist <= radius:
            nearby.append({"name": row["name"], "distance": round(dist)})
    return sorted(nearby, key=lambda x: x["distance"])

def query_hospitals_nearby(conn, lat, lng, radius):
    cursor = conn.cursor()
    cursor.execute("SELECT name, lat, lng, type FROM hospitals")
    rows = cursor.fetchall()
    nearby = []
    for row in rows:
        dist = haversine(lat, lng, row["lat"], row["lng"])
        if dist <= radius:
            nearby.append({"name": row["name"], "distance": round(dist), "type": row["type"]})
    return sorted(nearby, key=lambda x: x["distance"])

def get_radius_result(conn, table, lat, lng):
    for radius in [RADIUS_PRIMARY, RADIUS_SECONDARY, RADIUS_TERTIARY]:
        result = query_nearby(conn, table, lat, lng, radius)
        if result:
            return result, radius
    return [], RADIUS_TERTIARY

def get_hospital_radius_result(conn, lat, lng):
    for radius in [RADIUS_PRIMARY, RADIUS_SECONDARY, RADIUS_TERTIARY]:
        result = query_hospitals_nearby(conn, lat, lng, radius)
        if result:
            return result, radius
    return [], RADIUS_TERTIARY

def count_lines_1km(conn, lat, lng):
    """반경 1km 내 지하철 노선 수 (distinct lines)"""
    cursor = conn.cursor()
    cursor.execute("SELECT line, lat, lng FROM subway_stations")
    lines = set()
    for row in cursor.fetchall():
        if haversine(lat, lng, row["lat"], row["lng"]) <= 1000:
            lines.add(row["line"])
    return len(lines)

def _get_aging_data(lat: float, lng: float, conn) -> dict:
    """building_by_dong에서 평균 건축연도 조회 → 노후도 점수 반환"""
    dong_name = None
    gu_name   = None
    bjd_code  = None
    try:
        res = requests.get(
            "https://dapi.kakao.com/v2/local/geo/coord2regioncode.json",
            headers={"Authorization": f"KakaoAK {KAKAO_API_KEY}"},
            params={"x": lng, "y": lat}, timeout=5
        ).json()
        for doc in res.get("documents", []):
            if doc.get("region_type") == "B":
                dong_name = (doc.get("region_4depth_name") or
                             doc.get("region_3depth_name", "")).strip()
                gu_name  = doc.get("region_2depth_name", "").strip()
                bjd_code = doc.get("code", "")
                break
    except Exception:
        pass

    avg_build_year, age, score = None, None, 10
    fallback_city = None

    # Step 1: 정확 동 매칭
    if dong_name:
        r = conn.execute(
            "SELECT avg_build_year FROM building_by_dong WHERE dong_name LIKE ?",
            (f"%{dong_name}%",)
        ).fetchone()
        if r and r["avg_build_year"]:
            avg_build_year = round(r["avg_build_year"], 1)

    # Step 2: "동탄" 포함 동들 평균
    if avg_build_year is None:
        r = conn.execute(
            "SELECT AVG(avg_build_year) FROM building_by_dong WHERE dong_name LIKE '%동탄%'"
        ).fetchone()
        if r and r[0]:
            avg_build_year = round(r[0], 1)
            fallback_city  = "동탄구"

    # Step 3: 시군구 코드(앞 5자리) 기준 평균 — sigungu_code 컬럼 있을 때만 동작
    if avg_build_year is None and bjd_code and len(bjd_code) >= 5:
        try:
            r = conn.execute(
                "SELECT AVG(avg_build_year) FROM building_by_dong WHERE sigungu_code = ?",
                (bjd_code[:5],)
            ).fetchone()
            if r and r[0]:
                avg_build_year = round(r[0], 1)
                fallback_city  = gu_name or bjd_code[:5]
        except Exception:
            pass  # 컬럼 미존재 시 무시

    # Step 4: 데이터 없으면 기본값 10점 유지 (광역 평균 fallback 없음)

    if avg_build_year is not None:
        age = 2025 - avg_build_year
        score = (20 if age >= 35 else
                 16 if age >= 25 else
                 12 if age >= 15 else
                 8  if age >= 5  else 4)

    return {
        "avg_build_year": avg_build_year,
        "age":            round(age, 1) if age is not None else None,
        "score":          score,
        "fallback_city":  fallback_city,
    }


MAJOR_TYPES = {"종합병원", "상급종합", "병원"}
GENERAL_TYPES = {"의원", "치과의원", "한의원"}

def build_type_breakdown(hospitals):
    major, general, special = [], [], []
    for h in hospitals:
        t = h.get("type", "")
        if t in MAJOR_TYPES:
            major.append(h)
        elif t in GENERAL_TYPES:
            general.append(h)
        else:
            special.append(h)
    return {"major": major, "general": general, "special": special}

@infra_bp.route("/infrastructure", methods=["GET"])
def analyze_infrastructure():
    lat = float(request.args.get("lat"))
    lng = float(request.args.get("lng"))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    subway, subway_radius = get_radius_result(conn, "subway_stations", lat, lng)
    lines_1km = count_lines_1km(conn, lat, lng)
    schools, school_radius = get_radius_result(conn, "schools", lat, lng)
    schools_500m = query_nearby(conn, "schools", lat, lng, 500)
    parks, park_radius = get_radius_result(conn, "parks", lat, lng)
    parks_500m = query_nearby(conn, "parks", lat, lng, 500)

    hospitals, hospital_radius = get_hospital_radius_result(conn, lat, lng)
    hospitals_500m = query_hospitals_nearby(conn, lat, lng, 500)

    aging = _get_aging_data(lat, lng, conn)

    conn.close()

    return jsonify({
        "subway": {
            "count": len(subway),
            "radius_used": subway_radius,
            "nearest": subway[:3],
            "lines_1km": lines_1km,
        },
        "schools": {
            "count": len(schools),
            "radius_used": school_radius,
            "nearest": schools[:3],
            "count_500m": len(schools_500m)
        },
        "parks": {
            "count": len(parks),
            "radius_used": park_radius,
            "nearest": parks[:3],
            "count_500m": len(parks_500m)
        },
        "hospitals": {
            "count": len(hospitals),
            "radius_used": hospital_radius,
            "nearest": hospitals[:3],
            "type_breakdown": build_type_breakdown(hospitals),
            "count_500m": len(hospitals_500m)
        },
        "aging": aging,
    })
