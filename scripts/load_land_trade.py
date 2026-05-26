"""
국토부 + 경기부동산포털 토지(매매) 실거래가 → SQLite (land_trade_by_dong)
서울 + 경기도 GTX-A 지역 CSV를 합쳐 단일 테이블로 관리
동 단위 최빈 용도지역(top_zone)도 함께 저장 → 경기도 용도지역 fallback에 활용

사용법:
  cd gen-city
  python3 scripts/load_land_trade.py
"""

import sys
import os
import re
import unicodedata
import sqlite3
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import DB_PATH

DOWNLOADS = os.path.expanduser("~/Downloads")
GTX_A_GYEONGGI = ["동탄", "지제", "수지", "기흥", "영통", "수정"]


def _find_files(directory: str, keyword: str) -> list[str]:
    kw_nfc = unicodedata.normalize("NFC", keyword)
    results = []
    for fname in os.listdir(directory):
        if kw_nfc in unicodedata.normalize("NFC", fname):
            results.append(os.path.join(directory, fname))
    return results


def normalize_dong(name: str) -> str:
    if not isinstance(name, str):
        return ""
    name = name.strip()
    name = re.sub(r"\d+[가나다라동]?$", "", name).strip()
    return name


def normalize_zone(name: str) -> str:
    """포털 용도지역명 → 국토부 표준 (지역 suffix 통일)"""
    if not isinstance(name, str) or not name.strip():
        return ""
    name = name.strip()
    if name.endswith("지역") or name.endswith("구역"):
        return name
    return name + "지역"


# ── 국토부 표준 포맷 ──
def load_molit_csv(path: str, area_filter: list[str] | None = None) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="cp949", skiprows=15, header=0, low_memory=False)
    df.columns = df.columns.str.strip()

    required = {"시군구", "계약면적", "거래금액(만원)"}
    if not required.issubset(df.columns):
        return pd.DataFrame()

    if area_filter:
        pattern = "|".join(area_filter)
        df = df[df["시군구"].str.contains(pattern, na=False)].copy()

    for col in ["거래금액(만원)", "계약면적"]:
        df[col] = pd.to_numeric(
            df[col].astype(str).str.replace(",", "").str.strip(), errors="coerce"
        )

    if "지분구분" in df.columns:
        df = df[df["지분구분"].astype(str).str.strip().isin(["", "-", "전체", "nan"]) | df["지분구분"].isna()]

    df = df.dropna(subset=["거래금액(만원)", "계약면적"])
    df = df[df["계약면적"] > 0]
    df["price_per_m2"] = df["거래금액(만원)"] / df["계약면적"]

    parts = df["시군구"].str.strip().str.split()
    df["gu_name"] = parts.str[-2]
    df["dong_name"] = parts.str[-1].apply(normalize_dong)
    df = df[df["dong_name"] != ""]

    df["zone"] = df["용도지역"].astype(str).str.strip() if "용도지역" in df.columns else ""

    return df[["gu_name", "dong_name", "price_per_m2", "계약면적", "zone"]].rename(
        columns={"계약면적": "area"}
    )


# ── 경기부동산포털 포맷 ──
def load_gyeonggi_portal_csv(path: str, area_filter: list[str]) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="cp949", low_memory=False)
    df.columns = df.columns.str.strip()

    required = {"SGG_NM", "UMD_NM", "AREA", "OBJ_AMT"}
    if not required.issubset(df.columns):
        return pd.DataFrame()

    pattern = "|".join(area_filter)
    df = df[
        df["SGG_NM"].str.contains(pattern, na=False) |
        df["UMD_NM"].str.contains(pattern, na=False)
    ].copy()

    df["AREA"] = pd.to_numeric(df["AREA"], errors="coerce")
    df["OBJ_AMT"] = pd.to_numeric(df["OBJ_AMT"], errors="coerce")

    if "JIBUN_GBN" in df.columns:
        df = df[~df["JIBUN_GBN"].astype(str).str.contains("지분", na=False)]

    df = df.dropna(subset=["OBJ_AMT", "AREA"])
    df = df[df["AREA"] > 0]
    df["price_per_m2"] = df["OBJ_AMT"] / df["AREA"]

    df["gu_name"] = df["SGG_NM"].str.replace(r"^경기도\s*", "", regex=True)
    df["dong_name"] = df["UMD_NM"].str.strip().apply(normalize_dong)
    df = df[df["dong_name"] != ""]

    zone_col = "USE_REGN_NM" if "USE_REGN_NM" in df.columns else None
    df["zone"] = df[zone_col].apply(normalize_zone) if zone_col else ""

    return df[["gu_name", "dong_name", "price_per_m2", "AREA", "zone"]].rename(
        columns={"AREA": "area"}
    )


def _top_zone(series: pd.Series) -> str:
    counts = series[series.str.strip() != ""].value_counts()
    return counts.index[0] if len(counts) > 0 else ""


def load():
    frames = []

    # 서울 — 국토부 포맷
    seoul_files = [
        f for f in _find_files(DOWNLOADS, "20260521")
        if f.endswith(".csv") and "토지" in unicodedata.normalize("NFC", os.path.basename(f))
    ]
    for path in seoul_files:
        print(f"서울 CSV: {os.path.basename(path)}")
        df = load_molit_csv(path, area_filter=None)
        print(f"  → {len(df)}건")
        frames.append(df)

    # 경기도 — 국토부 포맷
    gyeonggi_molit = [
        f for f in _find_files(DOWNLOADS, "20260519")
        if f.endswith(".csv") and "토지" in unicodedata.normalize("NFC", os.path.basename(f))
    ]
    for path in gyeonggi_molit:
        print(f"경기도(국토부) CSV: {os.path.basename(path)}")
        df = load_molit_csv(path, area_filter=GTX_A_GYEONGGI)
        print(f"  → {len(df)}건 (GTX-A 필터)")
        frames.append(df)

    # 경기도 — 포털 포맷
    gyeonggi_portal = [
        f for f in _find_files(DOWNLOADS, "경기도")
        if f.endswith(".csv") and "토지" in unicodedata.normalize("NFC", os.path.basename(f))
    ]
    for path in gyeonggi_portal:
        df_molit = load_molit_csv(path, area_filter=GTX_A_GYEONGGI)
        if len(df_molit) > 0:
            print(f"경기도(국토부) CSV: {os.path.basename(path)} → {len(df_molit)}건")
            frames.append(df_molit)
        else:
            print(f"경기도(포털) CSV: {os.path.basename(path)}")
            df = load_gyeonggi_portal_csv(path, GTX_A_GYEONGGI)
            print(f"  → {len(df)}건 (GTX-A 필터)")
            frames.append(df)

    if not frames:
        print("처리할 CSV 파일이 없습니다.")
        return

    all_df = pd.concat(frames, ignore_index=True)
    all_df = all_df[(all_df["price_per_m2"] > 0) & (all_df["price_per_m2"] < 100000)]
    print(f"\n합산 총 거래: {len(all_df)}건")

    agg = (
        all_df.groupby(["dong_name", "gu_name"])
        .agg(
            avg_land_price_per_m2=("price_per_m2", "mean"),
            total_area=("area", "sum"),
            count=("price_per_m2", "count"),
            top_zone=("zone", _top_zone),
        )
        .reset_index()
    )

    print(f"동 집계: {len(agg)}개 동")
    print("top_zone 분포:\n", agg["top_zone"].value_counts().head(10).to_string())

    # 중복 dong_name 중 거래 건수 많은 쪽만 남김 (동명이 여러 구에 존재 가능)
    agg = agg.sort_values("count", ascending=False).drop_duplicates(subset=["dong_name"])

    conn = sqlite3.connect(DB_PATH)
    conn.execute("DROP TABLE IF EXISTS land_trade_by_dong")
    conn.execute("""
        CREATE TABLE land_trade_by_dong (
            dong_name TEXT,
            gu_name TEXT,
            avg_land_price_per_m2 REAL,
            total_area REAL,
            count INTEGER,
            top_zone TEXT
        )
    """)
    agg.to_sql("land_trade_by_dong", conn, if_exists="append", index=False)
    conn.commit()
    conn.close()

    print("land_trade_by_dong 저장 완료")
    print(agg.sort_values("count", ascending=False).head(10)
          [["dong_name", "gu_name", "avg_land_price_per_m2", "top_zone", "count"]]
          .to_string(index=False))


if __name__ == "__main__":
    load()
