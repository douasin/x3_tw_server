"""用戶的閱讀時間限制：設定、目前有沒有被鎖住、每一次閱讀訊號之後的更新。

兩條規則，依這位用戶所在時區的當地時間判斷現在是哪一種：
- 上班時間（勾選的星期幾、開始到結束之間）：當天這段時間裡累計的閱讀時間到了額度就鎖，鎖到上班時間結束。
- 其它時間：連續閱讀到了上限就鎖，鎖一段休息時間。中途自己停下來超過休息時間，或被鎖的休息時間過完，連續閱讀從頭算。
鎖住時可以延長：一次延長一段時間，一天有次數上限；延長的時間內兩條規則都不鎖。

設定存在 user_tab.reading_limit，只存和 DEFAULT_SETTINGS 不同的項目。
狀態存在 user_tab.reading_limit_state：
  sessionSeconds   目前這一段連續閱讀累計了幾秒
  restUntil        休息到什麼時候（伺服器當地時間，ISO 格式）；不在休息時沒有這一項
  extendedUntil    延長到什麼時候；沒有延長時沒有這一項
  extensionDay     extensionsUsed 是哪一天的（用戶當地的日期，ISO 格式）
  extensionsUsed   那一天已經延長幾次
程式裡的時間除了特別說明的以外，都是伺服器的當地時間（不帶時區）。
"""

import datetime as dt
import re
import zoneinfo

from novellib import reading_time, setting

DEFAULT_SETTINGS = {
    "enabled": False,
    "timezone": "Asia/Taipei",
    "workDays": [0, 1, 2, 3, 4],      # 星期一是 0
    "workStart": "09:00",
    "workEnd": "18:00",
    "workQuotaMinutes": 30,           # 上班時間一天總共可以讀幾分鐘
    "readMinutes": 50,                # 其它時間連續讀幾分鐘就要休息
    "restMinutes": 10,                # 休息幾分鐘
    "idleSeconds": None,              # 幾秒沒有翻頁或捲動算人不在；None 是用全站的預設
    "extensionMinutes": 5,            # 一次延長幾分鐘
    "extensionsPerDay": 2,            # 一天可以延長幾次
    "flightDays": [],                 # 飛機日（用戶當地的日期 YYYY-MM-DD）：這些日子整天不受限制，也可以離線閱讀
}
MAX_FLIGHT_DAYS = 60
# 飛機日的前幾天起可以先把書下載到裝置上（離線閱讀仍然只有飛機日當天）
FLIGHT_DOWNLOAD_DAYS_AHEAD = 7
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
REASON_WORK = "work"
REASON_REST = "rest"


class ReadingLocked(Exception):
    """這位用戶現在被閱讀時間限制鎖住；status 是 status_of 的回傳值。"""

    def __init__(self, status):
        super().__init__("reading is locked")
        self.status = status


def settings_of(user):
    return {**DEFAULT_SETTINGS, **user.reading_limit}


def idle_seconds_of(settings):
    return settings["idleSeconds"] or setting.reading_idle_threshold_seconds()


def minutes_of_time_text(text):
    hours, minutes = TIME_PATTERN.match(text).groups()
    return int(hours) * 60 + int(minutes)


def validated_settings(values):
    """把管理頁送來的設定整理成可以存的樣子（每一項都給齊）；有一項不合規定就丟 ValueError。"""
    def whole_number(name, lowest, highest):
        value = values.get(name)
        if isinstance(value, bool) or not isinstance(value, int) or not lowest <= value <= highest:
            raise ValueError(f"{name} 要是 {lowest} 到 {highest} 的整數")
        return value

    timezone = str(values.get("timezone", ""))
    if timezone not in zoneinfo.available_timezones():
        raise ValueError("沒有這個時區")
    work_days = values.get("workDays")
    if not isinstance(work_days, list) or any(isinstance(day, bool) or day not in range(7) for day in work_days):
        raise ValueError("workDays 要是 0 到 6 的清單，星期一是 0")
    work_start, work_end = str(values.get("workStart", "")), str(values.get("workEnd", ""))
    if not TIME_PATTERN.match(work_start) or not TIME_PATTERN.match(work_end):
        raise ValueError("上班時間要寫成 HH:MM")
    if minutes_of_time_text(work_start) >= minutes_of_time_text(work_end):
        raise ValueError("上班的開始時間要早於結束時間")
    if minutes_of_time_text(work_start) % reading_time.BUCKET_MINUTES or minutes_of_time_text(work_end) % reading_time.BUCKET_MINUTES:
        raise ValueError(f"上班時間的分鐘要是 {reading_time.BUCKET_MINUTES} 的倍數")
    idle_seconds = values.get("idleSeconds")
    flight_days = values.get("flightDays", [])
    if not isinstance(flight_days, list) or len(flight_days) > MAX_FLIGHT_DAYS:
        raise ValueError(f"flightDays 要是最多 {MAX_FLIGHT_DAYS} 個日期的清單")
    try:
        flight_days = sorted({dt.date.fromisoformat(str(day)).isoformat() for day in flight_days})
    except ValueError:
        raise ValueError("飛機日要寫成 YYYY-MM-DD") from None
    return {
        "enabled": bool(values.get("enabled")),
        "timezone": timezone,
        "workDays": sorted(set(work_days)),
        "workStart": work_start,
        "workEnd": work_end,
        "workQuotaMinutes": whole_number("workQuotaMinutes", 0, 24 * 60),
        "readMinutes": whole_number("readMinutes", 1, 24 * 60),
        "restMinutes": whole_number("restMinutes", 1, 24 * 60),
        "idleSeconds": None if idle_seconds is None else whole_number("idleSeconds", 30, 3600),
        "extensionMinutes": whole_number("extensionMinutes", 1, 120),
        "extensionsPerDay": whole_number("extensionsPerDay", 0, 50),
        "flightDays": flight_days,
    }


def store_settings(user, values):
    """存這位用戶的限制設定（只存和預設不同的項目）。有一項不合規定就丟 ValueError。"""
    settings = validated_settings(values)
    user.reading_limit = {name: value for name, value in settings.items() if value != DEFAULT_SETTINGS[name]}
    user.save(update_fields=["reading_limit", "updated_at"])


def server_zone():
    return dt.datetime.now().astimezone().tzinfo


def in_user_zone(moment, settings):
    """伺服器當地時間換成這位用戶所在時區、帶時區的時間。"""
    return moment.replace(tzinfo=server_zone()).astimezone(zoneinfo.ZoneInfo(settings["timezone"]))


def in_server_time(moment):
    """帶時區的時間換成伺服器當地時間（不帶時區）。"""
    return moment.astimezone(server_zone()).replace(tzinfo=None)


def work_window_holding(now, settings):
    """now 落在上班時間裡時，回傳那一天上班時間的 (開始, 結束)，都是伺服器當地時間；不在上班時間裡時回 None。"""
    local = in_user_zone(now, settings)
    if local.weekday() not in settings["workDays"]:
        return None
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    start = midnight + dt.timedelta(minutes=minutes_of_time_text(settings["workStart"]))
    end = midnight + dt.timedelta(minutes=minutes_of_time_text(settings["workEnd"]))
    if not start <= local < end:
        return None
    return in_server_time(start), in_server_time(end)


def moment_in_state(state, name):
    return dt.datetime.fromisoformat(state[name]) if state.get(name) else None


def user_date_text(now, settings):
    """now 是這位用戶當地的哪一天（YYYY-MM-DD，一天從半夜開始）。"""
    return in_user_zone(now, settings).date().isoformat()


def is_flight_day(now, settings):
    return user_date_text(now, settings) in settings["flightDays"]


def flight_days_not_past(now, settings):
    """今天與之後的飛機日。"""
    today = user_date_text(now, settings)
    return [day for day in settings["flightDays"] if day >= today]


def extension_day_of(now, settings):
    """延長次數是照哪一天算的：用戶當地的日期，一天從 reading_time.DAY_START_HOUR 點開始。"""
    return (in_user_zone(now, settings) - dt.timedelta(hours=reading_time.DAY_START_HOUR)).date().isoformat()


def extensions_left(state, now, settings):
    used = state.get("extensionsUsed", 0) if state.get("extensionDay") == extension_day_of(now, settings) else 0
    return max(0, settings["extensionsPerDay"] - used)


def status_of(user, now):
    """這位用戶現在的限制狀況：
      enabled             現在有沒有限制在作用（有啟用，而且今天不是飛機日）；沒有時其它項目都沒有，
                          只在因為飛機日而沒有作用時多一項 flightDay: True
      locked              現在是不是被鎖住
      reason              被鎖住的原因 REASON_WORK 或 REASON_REST；沒被鎖住時是 None
      until               鎖到什麼時候；沒被鎖住時是 None
      remainingSeconds    沒被鎖住時，照現在的規則還可以讀幾秒
      extended            現在是不是在延長的時間裡
      extensionsLeft      今天還可以延長幾次
      extensionMinutes    一次延長幾分鐘
      timezone            這位用戶的時區
    """
    settings = settings_of(user)
    if not settings["enabled"]:
        return {"enabled": False}
    if is_flight_day(now, settings):
        return {"enabled": False, "flightDay": True}
    state = user.reading_limit_state
    status = {"enabled": True, "locked": False, "reason": None, "until": None, "extended": False,
              "extensionsLeft": extensions_left(state, now, settings), "extensionMinutes": settings["extensionMinutes"],
              "timezone": settings["timezone"]}
    extended_until = moment_in_state(state, "extendedUntil")
    if extended_until and now < extended_until:
        return {**status, "extended": True, "remainingSeconds": int((extended_until - now).total_seconds())}
    window = work_window_holding(now, settings)
    if window:
        used = reading_time.seconds_between(user.reading_code, window[0], window[1])
        remaining = settings["workQuotaMinutes"] * 60 - used
        if remaining <= 0:
            return {**status, "locked": True, "reason": REASON_WORK, "until": window[1], "remainingSeconds": 0}
        return {**status, "remainingSeconds": remaining}
    rest_until = moment_in_state(state, "restUntil")
    if rest_until and now < rest_until:
        return {**status, "locked": True, "reason": REASON_REST, "until": rest_until, "remainingSeconds": 0}
    # 還留著的 restUntil 已經過了：休息休完了，連續閱讀從頭算，延長的時間裡讀的不帶到下一段。
    session_seconds = 0 if rest_until else state.get("sessionSeconds", 0)
    return {**status, "remainingSeconds": max(0, settings["readMinutes"] * 60 - session_seconds)}


def count_reading_time_and_update_limit_state(user, now, book_id):
    """用戶 user 在 now 有一次閱讀的訊號，讀的是 book_id 這本書：計入閱讀時間，更新連續閱讀的累計；
    不在上班時間、連續閱讀到了上限、又不在延長的時間裡時，開始一段休息。回傳更新之後的 status_of。"""
    settings = settings_of(user)
    previous = user.last_activity_at
    seconds = reading_time.count_reading_time_and_mark_activity(user, now, idle_seconds_of(settings), book_id)
    state = dict(user.reading_limit_state)
    rested = previous is None or (now - previous).total_seconds() >= settings["restMinutes"] * 60
    state["sessionSeconds"] = 0 if rested else state.get("sessionSeconds", 0) + seconds
    rest_until = moment_in_state(state, "restUntil")
    if rest_until and now >= rest_until:
        del state["restUntil"]
        rest_until = None
        state["sessionSeconds"] = 0
    extended_until = moment_in_state(state, "extendedUntil")
    extended = bool(extended_until) and now < extended_until
    if (settings["enabled"] and not is_flight_day(now, settings) and not extended and not rest_until
            and not work_window_holding(now, settings)
            and state["sessionSeconds"] >= settings["readMinutes"] * 60):
        state["restUntil"] = (now + dt.timedelta(minutes=settings["restMinutes"])).isoformat()
        state["sessionSeconds"] = 0
    user.reading_limit_state = state
    user.save(update_fields=["reading_limit_state", "updated_at"])
    return status_of(user, now)


def use_one_extension(user, now):
    """用掉今天的一次延長，從 now 起延長一段時間。現在沒被鎖住，或今天的次數用完時丟 ValueError。回傳之後的 status_of。"""
    settings = settings_of(user)
    status = status_of(user, now)
    if not status.get("locked"):
        raise ValueError("現在沒有被鎖住")
    if status["extensionsLeft"] <= 0:
        raise ValueError("今天的延長次數用完了")
    state = dict(user.reading_limit_state)
    day = extension_day_of(now, settings)
    state["extensionsUsed"] = (state.get("extensionsUsed", 0) if state.get("extensionDay") == day else 0) + 1
    state["extensionDay"] = day
    state["extendedUntil"] = (now + dt.timedelta(minutes=settings["extensionMinutes"])).isoformat()
    user.reading_limit_state = state
    user.save(update_fields=["reading_limit_state", "updated_at"])
    return status_of(user, now)
