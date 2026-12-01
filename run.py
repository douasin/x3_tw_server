"""啟動書庫 server，並印出管理頁的網址與要放進閱讀器的設定。

用法：python run.py

第一次啟動會在這個資料夾裡建立資料庫與放書、封面、桌布的資料夾。設定都有預設值；要改就在這個資料夾放一個
.env 檔（每行 名稱=值），可用的名稱見 novellib/config.py。
"""

import json
import socket
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from novellib.config import DASH_PATH, DASH_PIN, DASH_PORT, DEVICE_PATH  # noqa: E402


def address_on_the_local_network():
    """這台電腦在區域網路裡的位址。只是問作業系統「往外連時會用哪個位址」，不送出任何資料；問不到時回 127.0.0.1。"""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def main():
    address = address_on_the_local_network()
    device_url = f"http://{address}:{DASH_PORT}/{DEVICE_PATH}/"
    print(f"管理頁（這台電腦）      http://127.0.0.1:{DASH_PORT}/{DASH_PATH}/")
    print(f"管理頁（同一個網路裡）  http://{address}:{DASH_PORT}/{DASH_PATH}/")
    print(f"寫入要不要 PIN          {'要' if DASH_PIN else '不用'}")
    print()
    print("閱讀器的設定：把下面這一行存成 library_sync.json，放到 SD 卡的根目錄。")
    print(json.dumps({"url": device_url}, ensure_ascii=False))
    print()
    print("按 Ctrl+C 結束。", flush=True)

    from admin import server

    server.main()


main()
