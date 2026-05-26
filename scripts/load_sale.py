"""
국토부 아파트 매매 실거래가 CSV → SQLite (sale_by_dong 테이블)

사용법:
  python scripts/load_sale.py                  # data/sale.csv 기본 경로
  python scripts/load_sale.py data/sale2.csv   # 경로 직접 지정

CSV 컬럼(국토부 표준):
  시군구, 법정동, 지번, 단지명, 전용면적(㎡), 거래금액(만원), 계약년, 계약월, ...
"""

import sys
import os
import re
import sqlite3
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from config import DB_PATH

CSV_PATH = sys.argv[1] if len(sys.argv) > 1 else "data/sale.csv"


def normalize_dong(name: str) -> str:
    if not isinstance(name, str):
        return ""
    name = name.strip()
    name = re.sub(r"\d+[가나다라동]?$", "", name).strip()
    return name


def load(csv_path: str):
    print(f"CSV 읽는 중: {csv_path}")
    df = pd.read_csv(csv_path, encoding="cp949", skiprows=15, header=0)

    df.columns = df.columns.str.strip()

    required = {"시군구", "전용면적(㎡)", "거래금액(만원)"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV에 필요한 컬럼이 없습니다: {missing}\n실제 컬럼: {list(df.columns)}")

    for col in ["거래금액(만원)", "전용면적(㎡)"]:
        df[col] = pd.to_numeric(
            df[col].astype(str).str.replace(",", "").str.strip(),
            errors="coerce"
        )

    df = df.dropna(subset=["거래금액(만원)", "전용면적(㎡)"])

    df["gu_name"] = df["시군구"].str.strip().str.split(" ").str[-2]
    df["dong_name"] = df["시군구"].str.strip().str.split(" ").str[-1]
    df["dong_name"] = df["dong_name"].apply(normalize_dong)
    df = df[df["dong_name"] != ""]

    agg = (
        df.groupby(["dong_name", "gu_name"])
        .agg(
            avg_sale_price=("거래금액(만원)", "mean"),
            avg_area=("전용면적(㎡)", "mean"),
            count=("거래금액(만원)", "count"),
        )
        .reset_index()
    )

    print(f"동 집계 결과: {len(agg)}개 동")

    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sale_by_dong (
            dong_name TEXT PRIMARY KEY,
            gu_name TEXT,
            avg_sale_price REAL,
            avg_area REAL,
            count INTEGER
        )
    """)
    conn.execute("DELETE FROM sale_by_dong")
    agg.to_sql("sale_by_dong", conn, if_exists="replace", index=False)
    conn.commit()
    conn.close()

    print("sale_by_dong 테이블 저장 완료")
    print(agg.sort_values("count", ascending=False).head(10).to_string(index=False))


if __name__ == "__main__":
    load(CSV_PATH)
