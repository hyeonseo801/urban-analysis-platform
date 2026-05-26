import re
import requests
from flask import Blueprint, request, jsonify
from database.models import get_connection
from config import KAKAO_API_KEY

investment_bp = Blueprint("investment", __name__)


def _kakao_dong(lat: float, lng: float) -> tuple[str | None, str | None]:
    """Kakao 역지오코딩 → (법정동 이름, 구 이름)"""
    url = "https://dapi.kakao.com/v2/local/geo/coord2regioncode.json"
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    try:
        res = requests.get(url, headers=headers, params={"x": lng, "y": lat}, timeout=5).json()
    except Exception:
        return None, None
    for doc in res.get("documents", []):
        if doc.get("region_type") == "B":
            return doc.get("region_3depth_name"), doc.get("region_2depth_name")
    return None, None


def _normalize(name: str) -> str:
    if not isinstance(name, str):
        return ""
    return re.sub(r"\d+[가나다라동]?$", "", name.strip()).strip()


def _query_land_trade(conn, dong: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM land_trade_by_dong WHERE dong_name = ?", (dong,)
    ).fetchone()
    return dict(row) if row else None


def _query_apt_rent(conn, dong: str) -> dict | None:
    row = conn.execute(
        "SELECT * FROM rent_by_dong WHERE dong_name = ?", (dong,)
    ).fetchone()
    return dict(row) if row else None


def _query_apt_sale(conn, dong: str) -> dict | None:
    row = conn.execute(
        "SELECT avg_sale_price, avg_area FROM sale_by_dong WHERE dong_name LIKE ?",
        (f"%{dong}%",)
    ).fetchone()
    return dict(row) if row else None


def _land_rank_in_gu(conn, gu: str, price_per_m2: float) -> dict:
    """현재 동의 구 내 토지 단가 순위 (백분위)"""
    total = conn.execute(
        "SELECT COUNT(*) FROM land_trade_by_dong WHERE gu_name LIKE ?",
        (f"%{gu}%",)
    ).fetchone()[0]
    if total == 0:
        return {"rank_pct": None, "gu_total": 0}
    rank_above = conn.execute(
        "SELECT COUNT(*) FROM land_trade_by_dong WHERE gu_name LIKE ? AND avg_land_price_per_m2 > ?",
        (f"%{gu}%", price_per_m2)
    ).fetchone()[0]
    rank_pct = round((rank_above + 1) / total, 3)
    return {"rank_pct": rank_pct, "gu_total": total}


def _nearby_land(conn, gu: str) -> list[dict]:
    rows = conn.execute("""
        SELECT dong_name, avg_land_price_per_m2, count
        FROM land_trade_by_dong
        WHERE gu_name = ?
        ORDER BY count DESC
        LIMIT 8
    """, (gu,)).fetchall()
    return [dict(r) for r in rows]


@investment_bp.route("/investment", methods=["GET"])
def get_investment():
    try:
        lat = float(request.args.get("lat"))
        lng = float(request.args.get("lng"))
    except (TypeError, ValueError):
        return jsonify({"error": "lat, lng 파라미터 필요"}), 400

    dong_raw, gu = _kakao_dong(lat, lng)
    if not dong_raw:
        return jsonify({"error": "동 정보를 가져올 수 없습니다"}), 502

    dong_norm = _normalize(dong_raw)

    conn = get_connection()

    # ── 토지 실거래가 ──
    land = _query_land_trade(conn, dong_norm) or _query_land_trade(conn, dong_raw)

    # ── 아파트 (기존 로직 유지) ──
    rent = _query_apt_rent(conn, dong_norm) or _query_apt_rent(conn, dong_raw)
    apt_sale = _query_apt_sale(conn, dong_norm)

    row_building = conn.execute(
        "SELECT avg_build_year FROM building_by_dong WHERE dong_name LIKE ?",
        (f"%{dong_norm}%",)
    ).fetchone()
    avg_build_year = round(row_building[0]) if row_building else None

    nearby_land = _nearby_land(conn, gu) if gu else []
    rank_info = _land_rank_in_gu(conn, gu, land["avg_land_price_per_m2"]) if (land and gu) else {"rank_pct": None, "gu_total": 0}
    conn.close()

    result: dict = {
        "dong": dong_norm or dong_raw,
        "avg_build_year": avg_build_year,
    }

    # ── 토지 실거래가 블록 ──
    if land:
        price_per_m2 = land["avg_land_price_per_m2"]  # 만원/㎡
        count = land["count"]
        confidence = "high" if count >= 20 else ("medium" if count >= 5 else "low")
        result["land_trade"] = {
            "avg_price_per_m2": round(price_per_m2, 1),
            "count": count,
            "confidence": confidence,
            "rank_pct": rank_info["rank_pct"],
            "gu_total": rank_info["gu_total"],
            "nearby": [
                {
                    "dong": r["dong_name"],
                    "price": round(r["avg_land_price_per_m2"], 1),
                    "is_current": r["dong_name"] == dong_norm,
                }
                for r in nearby_land
            ],
        }
    else:
        result["land_trade"] = None

    # ── 아파트 NOI / Cap Rate 블록 ──
    if rent:
        avg_rent = rent["avg_monthly_rent"]
        avg_area = rent["avg_area"]
        annual_rent = avg_rent * 12 * 0.85
        operating_cost = annual_rent * 0.22
        noi = annual_rent - operating_cost
        noi_per_m2 = noi / avg_area if avg_area else None

        cap_rate = None
        sale_price_per_m2 = None
        if apt_sale:
            s_price = apt_sale["avg_sale_price"]
            s_area = apt_sale["avg_area"]
            if s_area:
                sale_price_per_m2 = s_price / s_area
            if sale_price_per_m2 and noi_per_m2:
                cap_rate = round(noi_per_m2 / sale_price_per_m2 * 100, 2)

        apt_confidence = (
            "high" if rent["count"] >= 30 else
            ("medium" if rent["count"] >= 10 else "low")
        )

        result["apt"] = {
            "avg_monthly_rent": round(avg_rent, 1),
            "avg_area": round(avg_area, 1),
            "noi_per_m2": round(noi_per_m2, 2) if noi_per_m2 else None,
            "sale_price_per_m2": round(sale_price_per_m2, 1) if sale_price_per_m2 else None,
            "cap_rate": cap_rate,
            "confidence": apt_confidence,
            "sample_count": rent["count"],
        }

        if avg_area < 30:
            result["apt"]["warning"] = "소형 주거(고시원·원룸 등) 위주 데이터로 정확도가 낮을 수 있습니다"
    else:
        result["apt"] = None

    if not land and not rent:
        return jsonify({
            "error": True,
            "message": "해당 동의 토지 거래 데이터가 없습니다. (거래량 부족 또는 미수집 지역)"
        })

    return jsonify(result)
