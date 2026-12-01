"""Django 設定：只用 ORM 與 SQLite 連線，不跑 migrate。"""

from novellib.config import DB_PATH

SECRET_KEY = "novellib-orm-only"
INSTALLED_APPS = ["novellib"]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": str(DB_PATH),
        # 兩個容器（worker 與 admin）共用同一檔；鎖等待拉長，避免 "database is locked"。
        # transaction_mode=IMMEDIATE：交易一開始就拿寫鎖並等待，避免 WAL 下「讀完再寫」升級失敗直接報 locked
        "OPTIONS": {"timeout": 30, "transaction_mode": "IMMEDIATE"},
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
TIME_ZONE = "Asia/Taipei"
USE_TZ = False
