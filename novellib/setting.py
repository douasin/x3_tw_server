"""setting_tab 的讀寫：執行期可調的鍵值（worker 暫停、更新頻率的門檻、連續失敗的上限、兩件工作的間隔、手機條碼）。"""

import re

WORKER_PAUSED = "worker.paused"
DAILY_UNREAD_CHAPTERS = "schedule.daily_unread_chapters"    # 還沒讀的章數在這個數以內：每天檢查
WEEKLY_UNREAD_CHAPTERS = "schedule.weekly_unread_chapters"  # 超過上一個、在這個數以內：每週檢查；再多：每月
FAILURE_LIMIT = "schedule.failure_limit"                    # 連續失敗到這個次數就不再自動排入
PAUSE_BETWEEN_JOBS_SECONDS = "worker.pause_between_jobs_seconds"
INVOICE_CARRIER = "device.invoice_carrier"                  # 發票的手機條碼，同步時交給裝置；空字串是沒有設
# 手機條碼：/ 開頭，後面 7 個字，只會是數字、大寫英文字母與 + - .
INVOICE_CARRIER_PATTERN = re.compile(r"^/[0-9A-Z+\-.]{7}$")

READING_IDLE_THRESHOLD_SECONDS = "reading.idle_threshold_seconds"  # 線上閱讀幾秒沒有翻頁或捲動就算人不在
# 一份閱讀記錄離線時讀的時間補交到哪個時間點為止；鍵是這個開頭加上那份閱讀記錄的代號
OFFLINE_READING_REPORTED_UNTIL_PREFIX = "reading.offline_reported_until."
OWNER_LAST_ACTIVITY_AT = "reading.owner_last_activity_at"  # 書架主人在線上閱讀器最後一次閱讀訊號的時間（ISO 格式）；還沒有時是空字串
WALLPAPER_LAYOUT = "wallpaper.layout"  # 桌布的配置（JSON）；還沒存過時是空字串。內容見 novellib.wallpaper_layout
# 字型的補充檔（novellib.font_supplement）：要補的字碼清單、補不了的字碼清單（都是 JSON 陣列，還沒有時是空字串）、
# 最後一次產生的那一組補充檔的版本（還沒產生過時是空字串）
FONT_SUPPLEMENT_CODEPOINTS = "font.supplement_codepoints"
FONT_UNAVAILABLE_CODEPOINTS = "font.unavailable_codepoints"
FONT_SUPPLEMENTS_VERSION = "font.supplements_version"

DEFAULTS = {
    INVOICE_CARRIER: "",
    READING_IDLE_THRESHOLD_SECONDS: "180",
    OWNER_LAST_ACTIVITY_AT: "",
    WALLPAPER_LAYOUT: "",
    FONT_SUPPLEMENT_CODEPOINTS: "",
    FONT_UNAVAILABLE_CODEPOINTS: "",
    FONT_SUPPLEMENTS_VERSION: "",
    WORKER_PAUSED: "0",
    DAILY_UNREAD_CHAPTERS: "10",
    WEEKLY_UNREAD_CHAPTERS: "60",
    FAILURE_LIMIT: "3",
    PAUSE_BETWEEN_JOBS_SECONDS: "60",
}


def get_setting(key):
    from novellib.model.system import SettingTab

    row = SettingTab.objects.filter(key=key).first()
    if row is None:
        return DEFAULTS[key]
    return row.value


def offline_reading_reported_until(reading_code):
    """這份閱讀記錄離線時讀的時間補交到哪個時間點為止（ISO 格式）；還沒交過時是空字串。"""
    from novellib.model.system import SettingTab

    row = SettingTab.objects.filter(key=OFFLINE_READING_REPORTED_UNTIL_PREFIX + reading_code).first()
    return row.value if row else ""


def set_offline_reading_reported_until(reading_code, value):
    set_setting(OFFLINE_READING_REPORTED_UNTIL_PREFIX + reading_code, value)


def set_setting(key, value):
    from novellib.model.system import SettingTab

    SettingTab.objects.update_or_create(key=key, defaults={"value": str(value)})


def is_worker_paused():
    return get_setting(WORKER_PAUSED) == "1"


def daily_unread_chapters():
    return int(get_setting(DAILY_UNREAD_CHAPTERS))


def weekly_unread_chapters():
    return int(get_setting(WEEKLY_UNREAD_CHAPTERS))


def failure_limit():
    return int(get_setting(FAILURE_LIMIT))


def pause_between_jobs_seconds():
    return float(get_setting(PAUSE_BETWEEN_JOBS_SECONDS))


def reading_idle_threshold_seconds():
    return int(get_setting(READING_IDLE_THRESHOLD_SECONDS))


def invoice_carrier():
    return get_setting(INVOICE_CARRIER)


def set_invoice_carrier(code):
    """存手機條碼；空字串是清掉。格式不對時丟 ValueError。"""
    if code and not INVOICE_CARRIER_PATTERN.match(code):
        raise ValueError("手機條碼的格式是 / 開頭加 7 個字（數字、大寫英文字母、+ - .）")
    set_setting(INVOICE_CARRIER, code)
