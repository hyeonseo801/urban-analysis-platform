"""
경기도 건축물대장 집합건축물 표제부 SHP (AL_D164_41) → SQLite (building_by_dong 테이블)
기존 D162 데이터와 weighted average 방식으로 upsert.

사용법:
  cd gen-city
  python scripts/load_building_d164.py [SHP경로]
"""

import sys, os, sqlite3
import geopandas as gpd
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import DB_PATH

DEFAULT_SHP = os.path.expanduser(
    "~/Downloads/AL_D164_41_20260115/AL_D164_41_20260115.shp"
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


def parse_addr(addr):
    parts = str(addr).strip().split()
    if len(parts) < 3:
        return None, None
    dong = parts[-1]
    gu   = "".join(parts[1:-1])
    return dong, gu


def load(shp_path: str):
    print(f"SHP 읽는 중: {shp_path}")
    gdf = gpd.read_file(shp_path, ignore_geometry=True)
    print(f"전체 행 수: {len(gdf):,}")

    gdf["addr"] = gdf["A3"].apply(fix_encoding)

    pattern = "|".join(GTX_CITIES)
    mask = gdf["addr"].str.contains(pattern, na=False)
    df = gdf[mask].copy()
    print(f"GTX-A 필터 후: {len(df):,}건")
    print("시군구별 건수:")
    print(df["addr"].str.split().str[1].value_counts().to_string())

    df["year"] = pd.to_numeric(
        df["A35"].astype(str).str[:4], errors="coerce"
    )
    df = df[(df["year"] >= 1945) & (df["year"] <= 2025)]
    print(f"\n유효 연도 행: {len(df):,}건")

    parsed     = df["addr"].apply(parse_addr)
    df["dong"] = parsed.str[0]
    df["gu"]   = parsed.str[1]
    df = df.dropna(subset=["dong", "gu"])

    new_agg = (
        df.groupby(["dong", "gu"])["year"]
        .agg(avg_build_year="mean", count="count")
        .reset_index()
        .rename(columns={"dong": "dong_name", "gu": "gu_name"})
    )
    new_agg["avg_build_year"] = new_agg["avg_build_year"].round(1)
    print(f"\nD164 집계 동 수: {len(new_agg)}개")

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    inserted, updated = 0, 0
    for _, row in new_agg.iterrows():
        existing = conn.execute(
            "SELECT avg_build_year, count FROM building_by_dong WHERE dong_name=? AND gu_name=?",
            (row["dong_name"], row["gu_name"])
        ).fetchone()

        if existing:
            old_year  = existing["avg_build_year"]
            old_count = existing["count"]
            new_year  = row["avg_build_year"]
            new_count = row["count"]
            merged_year  = round(
                (old_year * old_count + new_year * new_count) / (old_count + new_count), 1
            )
            merged_count = old_count + new_count
            conn.execute(
                "UPDATE building_by_dong SET avg_build_year=?, count=? WHERE dong_name=? AND gu_name=?",
                (merged_year, merged_count, row["dong_name"], row["gu_name"])
            )
            updated += 1
        else:
            conn.execute(
                "INSERT INTO building_by_dong (dong_name, gu_name, avg_build_year, count) VALUES (?,?,?,?)",
                (row["dong_name"], row["gu_name"], row["avg_build_year"], row["count"])
            )
            inserted += 1

    conn.commit()
    conn.close()

    print(f"\nupsert 완료: 신규 {inserted}개 동 삽입, 기존 {updated}개 동 업데이트")


if __name__ == "__main__":
    load(SHP_PATH)
