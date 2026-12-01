"""Django 連線與 DDL：建表與 ALTER 一律跑 sql/ 裡的 SQL 檔，不用 migrate。

CLI：python -m novellib.db apply-sql sql/alter/<檔名>.sql
"""

import os
import sys

import django
from django.db import connection

from novellib.config import DATA_DIR, SQL_DIR


def setup_django():
    """載入 Django 設定並註冊 model；每個進入點呼叫一次。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "novellib.settings")
    django.setup()


def create_tables_from_sql():
    """執行 sql/create_tables.sql 建表；全部 IF NOT EXISTS，可重複執行。
    同時把 DB 切成 WAL 模式（寫進檔案，設一次永久有效）：讀取不擋寫入。"""
    sql = (SQL_DIR / "create_tables.sql").read_text(encoding="utf-8")
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.executescript(sql)


def column_names(table):
    with connection.cursor() as cursor:
        cursor.execute(f"PRAGMA table_info({table})")
        return [row[1] for row in cursor.fetchall()]


def apply_sql_file(path):
    """跑一個 ALTER 檔；ALTER TABLE ADD COLUMN 的欄位已存在就跳過該檔（可重複執行）。"""
    sql = path.read_text(encoding="utf-8")
    for line in sql.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("ALTER TABLE") and "ADD COLUMN" in stripped.upper():
            parts = stripped.split()
            table = parts[2]
            column = parts[parts.index("COLUMN") + 1]
            if column in column_names(table):
                return f"skip: {table}.{column} 已存在"
    with connection.cursor() as cursor:
        cursor.executescript(sql)
    return f"applied: {path.name}"


def main(argv):
    from pathlib import Path

    if len(argv) != 2 or argv[0] != "apply-sql":
        raise SystemExit("用法：python -m novellib.db apply-sql <sql 檔>")
    setup_django()
    print(apply_sql_file(Path(argv[1])))


if __name__ == "__main__":
    main(sys.argv[1:])
