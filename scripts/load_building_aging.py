"""
건물 노후 분포 SHP → SQLite (building_by_dong 테이블)

buld_spanuat_dstrbt.shp에서 동별 평균 건축연도 집계 후 upsert.
현재 파일은 서울특별시 데이터 포함.
경기도 GTX-A 커버 시군구 필터 포함 (해당 데이터 있을 경우 자동 적재).

사용법:
  cd gen-city
  python scripts/load_building_aging.py [SHP경로]
  (기본: ~/Downloads/buld_spanuat_dstrbt/buld_spanuat_dstrbt.shp)
"""

import sys
import os
import sqlite3

import geopandas as gpd
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import DB_PATH

DEFAULT_SHP = os.path.expanduser(
    "~/Downloads/buld_spanuat_dstrbt/buld_spanuat_dstrbt.shp"
)
SHP_PATH = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SHP

GTX_CITIES = {"화성시", "평택시", "용인시", "수원시", "성남시"}


def parse_legaldong(legaldong: str):
    """
    "서울특별시 서초구 서초동"  → dong="서초동",  gu="서울특별시 서초구"
    "경기도 화성시동탄구 여울동" → dong="여울동",   gu="경기도 화성시동탄구"
    """
    parts = str(legaldong).strip().split()
    if len(parts) < 2:
        return None, None
    dong = parts[-1]
    gu   = " ".join(parts[:-1])
    return dong, gu


def load(shp_path: str):
    print(f"SHP 읽는 중: {shp_path}")
    gdf = gpd.read_file(shp_path, ignore_geometry=True)
    print(f"전체 행 수: {len(gdf)}")

    # USE_APRV_Y 에서 연도 추출 (YYYY-MM-DD 또는 YYYYMMDD)
    raw_year = gdf["USE_APRV_Y"].astype(str).str[:4]
    gdf["year"] = pd.to_numeric(raw_year, errors="coerce")
    gdf = gdf.dropna(subset=["year", "LEGALDONG"])
    gdf = gdf[(gdf["year"] >= 1900) & (gdf["year"] <= 2025)]

    # 시도 분류
    gdf["시도"] = gdf["LEGALDONG"].str.split().str[0]
    print("\n시도별 행 수:")
    print(gdf["시도"].value_counts().to_string())

    # GTX-A 경기도 필터
    gyeonggi_mask = gdf["LEGALDONG"].str.contains(
        "|".join(GTX_CITIES), na=False
    )
    seoul_mask = gdf["LEGALDONG"].str.startswith("서울특별시", na=False)
    target = gdf[gyeonggi_mask | seoul_mask].copy()
    print(f"\n적재 대상: {len(target)}건 (서울 {seoul_mask.sum()}건 / 경기 GTX-A {gyeonggi_mask.sum()}건)")

    # dong_name, gu_name 파싱
    parsed = target["LEGALDONG"].apply(parse_legaldong)
    target = target.copy()
    target["dong_name"] = parsed.str[0]
    target["gu_name"]   = parsed.str[1]
    target = target.dropna(subset=["dong_name", "gu_name"])

    # 동별 집계
    agg = (
        target.groupby(["dong_name", "gu_name"])["year"]
        .agg(avg_build_year="mean", count="count")
        .reset_index()
    )
    agg["avg_build_year"] = agg["avg_build_year"].round(1)
    print(f"\n집계 동 수: {len(agg)}개")

    # DB upsert
    conn = sqlite3.connect(DB_PATH)

    # 기존 서울+GTX경기 데이터 삭제 후 재삽입
    conn.execute("""
        DELETE FROM building_by_dong
        WHERE gu_name LIKE '서울특별시%'
           OR gu_name LIKE '%화성시%'
           OR gu_name LIKE '%평택시%'
           OR gu_name LIKE '%용인시%'
           OR gu_name LIKE '%수원시%'
           OR gu_name LIKE '%성남시%'
    """)
    agg.to_sql("building_by_dong", conn, if_exists="append", index=False)
    conn.commit()

    print(f"building_by_dong 삽입 완료: {len(agg)}개 동")

    # 검증
    cur = conn.execute("""
        SELECT gu_name, COUNT(*) as 동수
        FROM building_by_dong
        WHERE gu_name LIKE '서울특별시%'
        GROUP BY gu_name
        ORDER BY 동수 DESC
        LIMIT 5
    """)
    print("\n[서울 구별 동수 상위]")
    for r in cur: print(f"  {r[0]}: {r[1]}개 동")

    conn.close()


if __name__ == "__main__":
    load(SHP_PATH)
