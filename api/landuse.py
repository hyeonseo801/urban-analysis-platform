import re
import requests
from flask import Blueprint, request, jsonify
import shapefile
from shapely.geometry import Point, shape
from pyproj import Transformer
import os

from database.models import get_connection
from config import KAKAO_API_KEY

landuse_bp = Blueprint("landuse", __name__)

# ── 서울 UPIS SHP 로딩 ──
_polygons = []  # [(shapely_polygon, zone_name), ...]

def _load_shp():
    global _polygons
    shp_path = os.path.join(os.path.dirname(__file__), "..", "data", "UPIS_C_UQ111.shp")

    transformer = Transformer.from_crs("EPSG:5174", "EPSG:4326", always_xy=True)
    sf = shapefile.Reader(shp_path, encoding="cp949")
    fields = [f[0] for f in sf.fields[1:]]
    dgm_idx = fields.index("DGM_NM")

    for sr in sf.shapeRecords():
        zone_name = sr.record[dgm_idx]
        geom = shape(sr.shape.__geo_interface__)

        if geom.geom_type == "Polygon":
            exterior = [transformer.transform(x, y) for x, y in geom.exterior.coords]
            from shapely.geometry import Polygon
            poly = Polygon(exterior)
        elif geom.geom_type == "MultiPolygon":
            from shapely.geometry import MultiPolygon, Polygon
            polys = []
            for p in geom.geoms:
                exterior = [transformer.transform(x, y) for x, y in p.exterior.coords]
                polys.append(Polygon(exterior))
            poly = MultiPolygon(polys)
        else:
            continue

        _polygons.append((poly, zone_name))

    print(f"용도지역 폴리곤 {len(_polygons)}개 로딩 완료")

_load_shp()


def _normalize_dong(name: str) -> str:
    if not isinstance(name, str):
        return ""
    name = name.strip()
    name = re.sub(r"\d+[가나다라동]?$", "", name).strip()
    return name


def _kakao_dong(lat: float, lng: float) -> str | None:
    """Kakao 역지오코딩 → 법정동 이름 (정규화 포함)"""
    url = "https://dapi.kakao.com/v2/local/geo/coord2regioncode.json"
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    try:
        res = requests.get(url, headers=headers,
                           params={"x": lng, "y": lat}, timeout=3).json()
        for doc in res.get("documents", []):
            if doc.get("region_type") == "B":
                raw = doc.get("region_3depth_name", "")
                return _normalize_dong(raw)
    except Exception:
        pass
    return None


def _fallback_zone_from_db(dong_name: str) -> str | None:
    """land_trade_by_dong에서 동 단위 최빈 용도지역 반환"""
    conn = get_connection()
    row = conn.execute(
        "SELECT top_zone FROM land_trade_by_dong WHERE dong_name = ?",
        (dong_name,)
    ).fetchone()
    conn.close()
    if row and row["top_zone"] and row["top_zone"].strip():
        return row["top_zone"]
    return None


@landuse_bp.route("/landuse")
def get_landuse():
    try:
        lat = float(request.args.get("lat"))
        lng = float(request.args.get("lng"))
    except (TypeError, ValueError):
        return jsonify({"error": "lat, lng 파라미터 필요"}), 400

    point = Point(lng, lat)

    # 1차: 서울 UPIS SHP
    for poly, zone_name in _polygons:
        if poly.contains(point):
            return jsonify({"zone_name": zone_name, "source": "upis"})

    # 2차: Kakao 역지오코딩 → land_trade_by_dong top_zone (경기도 fallback)
    dong_name = _kakao_dong(lat, lng)
    if dong_name:
        zone = _fallback_zone_from_db(dong_name)
        if zone:
            return jsonify({
                "zone_name": zone,
                "source": "land_trade",
                "note": f"{dong_name} 실거래가 기반 대표 용도지역"
            })

    return jsonify({"zone_name": "미지정", "source": "none"})
