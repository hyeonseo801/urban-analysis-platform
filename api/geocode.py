from flask import Blueprint, request, jsonify
import requests
from config import KAKAO_API_KEY

geocode_bp = Blueprint("geocode", __name__)

@geocode_bp.route("/geocode", methods=["GET"])
def reverse_geocode():
    lat = request.args.get("lat")
    lng = request.args.get("lng")

    if not lat or not lng:
        return jsonify({"error": "lat, lng 파라미터 필요"}), 400

    url = "https://dapi.kakao.com/v2/local/geo/coord2regioncode.json"
    headers = {"Authorization": f"KakaoAK {KAKAO_API_KEY}"}
    params = {"x": lng, "y": lat}

    try:
        response = requests.get(url, headers=headers, params=params, timeout=5)
        data = response.json()
    except Exception:
        return jsonify({"error": "주소 서비스 일시 오류"}), 502

    if not data.get("documents"):
        return jsonify({"address": None, "region_1": None, "region_2": None, "region_3": None})

    region = data["documents"][0]
    return jsonify({
        "address": region.get("address_name"),
        "region_1": region.get("region_1depth_name"),
        "region_2": region.get("region_2depth_name"),
        "region_3": region.get("region_3depth_name"),
    })
