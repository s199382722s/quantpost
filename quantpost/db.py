"""SQLite 儲存：歷史價格（供後續量化指標使用）與 S&P 500 成分股快取。"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager

import pandas as pd

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS prices (
    ticker TEXT NOT NULL,
    date   TEXT NOT NULL,
    close  REAL,
    volume REAL,
    PRIMARY KEY (ticker, date)
);
CREATE TABLE IF NOT EXISTS macro_series (
    series TEXT NOT NULL,
    date   TEXT NOT NULL,
    value  REAL,
    PRIMARY KEY (series, date)
);
CREATE TABLE IF NOT EXISTS macro_fetch (
    series  TEXT PRIMARY KEY,
    fetched TEXT
);
CREATE TABLE IF NOT EXISTS calendar (
    id       TEXT PRIMARY KEY,
    title    TEXT,
    date_et  TEXT,
    impact   TEXT,
    forecast TEXT,
    previous TEXT,
    actual   TEXT
);
CREATE TABLE IF NOT EXISTS earn_day (
    date    TEXT PRIMARY KEY,
    fetched TEXT,
    rows    TEXT
);
CREATE TABLE IF NOT EXISTS earnings (
    symbol     TEXT NOT NULL,
    date       TEXT NOT NULL,
    timing     TEXT,
    name       TEXT,
    cap        REAL,
    fq         TEXT,
    eps_est    REAL,
    eps_act    REAL,
    surprise   REAL,
    react_date TEXT,
    reaction   REAL,
    PRIMARY KEY (symbol, date)
);
CREATE TABLE IF NOT EXISTS constituents (
    ticker TEXT PRIMARY KEY,
    name   TEXT,
    sector TEXT,
    updated TEXT
);
"""


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def save_prices(close: pd.DataFrame, volume: pd.DataFrame | None = None) -> int:
    """close / volume：index 為日期、columns 為代號的寬表。"""
    rows = []
    for ticker in close.columns:
        s = close[ticker].dropna()
        v = volume[ticker] if volume is not None and ticker in volume else None
        for dt, px in s.items():
            vol = None
            if v is not None:
                val = v.get(dt)
                vol = None if pd.isna(val) else float(val)
            rows.append((ticker, dt.strftime("%Y-%m-%d"), float(px), vol))
    with connect() as conn:
        conn.executemany("INSERT OR REPLACE INTO prices VALUES (?,?,?,?)", rows)
    return len(rows)


def save_constituents(df: pd.DataFrame, updated: str) -> None:
    with connect() as conn:
        conn.execute("DELETE FROM constituents")
        conn.executemany(
            "INSERT INTO constituents VALUES (?,?,?,?)",
            [(r.ticker, r.name, r.sector, updated) for r in df.itertuples()],
        )


def load_constituents() -> tuple[pd.DataFrame, str | None]:
    with connect() as conn:
        df = pd.read_sql("SELECT * FROM constituents", conn)
    updated = df["updated"].iloc[0] if len(df) else None
    return df, updated
