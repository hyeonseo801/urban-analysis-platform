"""
경기도 건축물대장 표제부 SHP (AL_D162_41) → SQLite (building_by_dong 테이블)
GTX-A 커버 시군구만 필터링하여 동별 평균 건축연도 집계 후 upsert.

컬럼 매핑:
  A3  = 소재지 (cp949 재인코딩 필요)
  A35 = 사용승인일 (YYYYMMDD 또는 YYYY)

사용법:
  cd gen-city
  python scripts/load_building_gyeonggi.py [SHP경로]
"""

import sys, os, sqlite3
import geopandas as gpd
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import DB_PATH

DEFAULT_SHP = os.path.expanduser(
    "~/Downloads/AL_D162_41_20260115/AL_D162_41_20260115.shp"
)
SHP_PATH = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SHP

GTX_CITIES = ["화성시", "평택시", "용인시", "수원시", "성남시"]


def fix_encoding(s):
    if isinstance(s, str):
        try:
            return s.encode("latin-1").decode("cp949", errors="replace")
        except Exception:
            return s
    return s


def load(shp_path: str):
    print(f"SHP 읽는 중: {shp_path}")
    gdf = gpd.read_file(shp_path, ignore_geometry=True)
    print(f"전체 행 수: {len(gdf):,}")

    # 인코딩 수정
    gdf["addr"] = gdf["A3"].apply(fix_encoding)

    # GTX-A 시군구 필터
    pattern = "|".join(GTX_CITIES)
    mask = gdf["addr"].str.contains(pattern, na=False)
    df = gdf[mask].copy()
    print(f"GTX-A 필터 후: {len(df):,}건")
    print("시군구별 건수:")
    print(df["addr"].str.split().str[1].value_counts().to_string())

    # 연도 추출 (A35: YYYYMMDD 또는 YYYY)
    df["year"] = pd.to_numeric(
        df["A35"].astype(str).str[:4], errors="coerce"
    )
    df = df[(df["year"] >= 1945) & (df["year"] <= 2025)]
    print(f"\n유효 연도 행: {len(df):,}건")

    # 소재지 파싱 → dong_name, gu_name
    # "경기도 화성시동탄구 여울동" → dong=여울동, gu=화성시동탄구
    # "경기도 성남시 수정구 신흥동" → dong=신흥동, gu=성남시수정구 (공백 제거)
    def parse_addr(addr):
        parts = str(addr).strip().split()
        if len(parts) < 3:
            return None, None
        dong = parts[-1]
        gu   = "".join(parts[1:-1])   # 시군구 사이 공백 제거 → "성남시수정구"
        return dong, gu

    parsed       = df["addr"].apply(parse_addr)
    df["dong"]   = parsed.str[0]
    df["gu"]     = parsed.str[1]
    df = df.dropna(subset=["dong", "gu"])

    # 동별 집계
    agg = (
        df.groupby(["dong", "gu"])["year"]
        .agg(avg_build_year="mean", count="count")
        .reset_index()
        .rename(columns={"dong": "dong_name", "gu": "gu_name"})
    )
    agg["avg_build_year"] = agg["avg_build_year"].round(1)
    print(f"\n집계 동 수: {len(agg)}개")

    # DB upsert (경기 GTX-A 기존 데이터 삭제 후 재삽입)
    conn = sqlite3.connect(DB_PATH)
    placeholders = " OR ".join(
        [f"gu_name LIKE '%{c}%'" for c in GTX_CITIES]
    )
    conn.execute(f"DELETE FROM building_by_dong WHERE {placeholders}")
    agg.to_sql("building_by_dong", conn, if_exists="append", index=False)
    conn.commit()
    conn.close()

    print(f"\nbuilding_by_dong 삽입 완료: {len(agg)}개 동")


if __name__ == "__main__":
    load(SHP_PATH)
