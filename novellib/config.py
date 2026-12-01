import datetime as dt
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SQL_DIR = BASE_DIR / "sql"
DATA_DIR = BASE_DIR / "data"
SHELF_DIR = Path(os.environ.get("NOVEL_SHELF_DIR", BASE_DIR / "shelf"))
COVERS_DIR = Path(os.environ.get("NOVEL_COVERS_DIR", BASE_DIR / "covers"))
# 桌布：原圖、轉給裝置的圖、給管理頁看的預覽圖各一個子資料夾
WALLPAPERS_DIR = Path(os.environ.get("NOVEL_WALLPAPERS_DIR", BASE_DIR / "wallpapers"))
LOGS_DIR = BASE_DIR / "logs"
BACKUP_DIR = Path(os.environ.get("NOVEL_BACKUP_DIR", BASE_DIR / "backups"))
ENV_PATH = BASE_DIR / ".env"


def load_env_file(path):
    """把 KEY=VALUE 的 .env 讀進環境變數；已存在的環境變數優先，不覆蓋。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


load_env_file(ENV_PATH)

DB_PATH = Path(os.environ.get("NOVEL_DB_PATH", DATA_DIR / "novel.sqlite"))

# 管理頁的路徑、寫入要驗的 PIN、埠。預設值適合只在自己的區域網路裡用：路徑是固定的字、沒有 PIN。
# 要讓外面連得到時，在 .env 把兩個路徑改成猜不到的字串並設 PIN。
DASH_PATH = os.environ.get("DASH_PATH", "admin").strip("/")
DASH_PIN = os.environ.get("DASH_PIN", "")
DASH_PORT = int(os.environ.get("DASH_PORT", "8080"))
# 裝置介面的路徑，和人看的頁面分開
DEVICE_PATH = os.environ.get("DEVICE_PATH", "device").strip("/")
# 匯入書時，還沒確認的檔案先放在這裡
IMPORT_STAGING_DIR = DATA_DIR / "import_staging"
BUILD_TAG_PATH = BASE_DIR / "BUILD_TAG"


def read_build_tag():
    """版本印記：環境變數優先，其次專案根目錄的 BUILD_TAG 檔（部署腳本產生），都沒有為 dev。"""
    if os.environ.get("BUILD_TAG"):
        return os.environ["BUILD_TAG"]
    if BUILD_TAG_PATH.exists():
        return BUILD_TAG_PATH.read_text(encoding="utf-8").strip()
    return "dev"


BUILD_TAG = read_build_tag()
PROCESS_STARTED_AT = dt.datetime.now()
