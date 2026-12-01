"""閱讀時間的計算：以「閱讀位置存進來」當作讀者有在讀的訊號（翻頁或捲動之後才會存）。

相鄰兩次訊號的間隔算成閱讀時間；間隔超過發呆門檻時只算到門檻為止，多出來的視為人不在。
算出來的秒數記在前一次訊號所在的時段（那段時間是從那一刻開始讀的）。
時間一律是伺服器的當地時間。
"""

import datetime as dt

# 一個時段的長度；上班時間等規則的時間點要落在時段的邊界上才算得準
BUCKET_MINUTES = 5
# 一天從這個鐘點開始算，免得半夜讀到一半換日
DAY_START_HOUR = 4


def bucket_start_of(moment):
    return moment.replace(minute=moment.minute - moment.minute % BUCKET_MINUTES, second=0, microsecond=0)


def day_start_of(moment):
    """moment 所屬的那一天從什麼時候開始。"""
    start = moment.replace(hour=DAY_START_HOUR, minute=0, second=0, microsecond=0)
    return start if moment >= start else start - dt.timedelta(days=1)


def add_seconds(reading_code, signal_at, book_id, seconds):
    """把 seconds 秒記在 signal_at 所在的時段、book_id 這本書上。"""
    from novellib.model import ReadingTimeTab

    row, _created = ReadingTimeTab.objects.get_or_create(
        reading_code=reading_code, bucket_start=bucket_start_of(signal_at), book_id=book_id)
    row.seconds += seconds
    row.save(update_fields=["seconds", "updated_at"])


def count_reading_time_and_mark_activity(user, now, idle_threshold_seconds, book_id):
    """讀者 user 在 now 有一次閱讀的訊號，讀的是 book_id 這本書：把它和上一次訊號之間的時間記成閱讀時間，
    並把 now 記成最後一次訊號。間隔超過 idle_threshold_seconds 時只算到這個秒數。回傳這次記了幾秒。"""
    previous = user.last_activity_at
    if previous is not None and now <= previous:
        return 0
    user.last_activity_at = now
    user.save(update_fields=["last_activity_at", "updated_at"])
    if previous is None:
        return 0
    seconds = min(int((now - previous).total_seconds()), idle_threshold_seconds)
    add_seconds(user.reading_code, previous, book_id, seconds)
    return seconds


def count_owner_reading_time_and_mark_activity(reading_code, now, idle_threshold_seconds, book_id):
    """書架主人在 now 有一次線上閱讀的訊號，讀的是 book_id 這本書；規則和用戶的相同，記在 reading_code 這份閱讀記錄。
    主人不是用戶，最後一次訊號的時間記在設定裡。回傳這次記了幾秒。"""
    from novellib import setting

    previous_text = setting.get_setting(setting.OWNER_LAST_ACTIVITY_AT)
    previous = dt.datetime.fromisoformat(previous_text) if previous_text else None
    if previous is not None and now <= previous:
        return 0
    setting.set_setting(setting.OWNER_LAST_ACTIVITY_AT, now.isoformat())
    if previous is None:
        return 0
    seconds = min(int((now - previous).total_seconds()), idle_threshold_seconds)
    add_seconds(reading_code, previous, book_id, seconds)
    return seconds


def count_reading_time_of_stretch(reading_code, book_id, started_at, gaps, idle_threshold_seconds):
    """一段事後交來的閱讀：第一次訊號在 started_at，之後每次訊號和前一次隔了 gaps 裡的那幾秒，讀的都是 book_id 這本書。
    和即時的訊號用同一條規則：每個間隔算成閱讀時間，超過 idle_threshold_seconds 時只算到這個秒數，
    記在前一次訊號所在的時段。回傳一共記了幾秒。"""
    # 先把每個時段的秒數加總，再一個時段寫一次：一段閱讀有幾百個間隔，卻只落在少數幾個時段
    seconds_of_bucket = {}
    signal_at = started_at
    for gap in gaps:
        bucket_start = bucket_start_of(signal_at)
        seconds_of_bucket[bucket_start] = seconds_of_bucket.get(bucket_start, 0) + min(gap, idle_threshold_seconds)
        signal_at += dt.timedelta(seconds=gap)
    for bucket_start, seconds in seconds_of_bucket.items():
        add_seconds(reading_code, bucket_start, book_id, seconds)
    return sum(seconds_of_bucket.values())


def seconds_per_day(reading_code, first_day_start):
    """從 first_day_start 那一天起，有閱讀的每一天各讀了幾秒：{那一天的日期: 秒數}。一天的起點見 DAY_START_HOUR。"""
    from novellib.model import ReadingTimeTab

    days = {}
    for bucket_start, seconds in ReadingTimeTab.objects.filter(
            reading_code=reading_code, bucket_start__gte=first_day_start).values_list("bucket_start", "seconds"):
        day = day_start_of(bucket_start).date()
        days[day] = days.get(day, 0) + seconds
    return days


def seconds_per_weekday_and_hour(reading_code, first_day_start):
    """從 first_day_start 起，星期幾的幾點各讀了幾秒：{(星期一是 0, 鐘點): 秒數}。照時段本身的時間，不照「一天的起點」。"""
    from novellib.model import ReadingTimeTab

    slots = {}
    for bucket_start, seconds in ReadingTimeTab.objects.filter(
            reading_code=reading_code, bucket_start__gte=first_day_start).values_list("bucket_start", "seconds"):
        slot = (bucket_start.weekday(), bucket_start.hour)
        slots[slot] = slots.get(slot, 0) + seconds
    return slots


def seconds_per_book(reading_code):
    """每本書一共讀了幾秒：{book_id: 秒數}；不知道哪本書的記在 0。"""
    from django.db.models import Sum

    from novellib.model import ReadingTimeTab

    return {row["book_id"]: row["total"] for row in
            ReadingTimeTab.objects.filter(reading_code=reading_code).values("book_id").annotate(total=Sum("seconds"))}


def seconds_between(reading_code, start, end):
    """這份閱讀記錄在 [start, end) 開始的各時段裡的閱讀秒數總和。"""
    from django.db.models import Sum

    from novellib.model import ReadingTimeTab

    total = ReadingTimeTab.objects.filter(reading_code=reading_code, bucket_start__gte=start, bucket_start__lt=end).aggregate(Sum("seconds"))
    return total["seconds__sum"] or 0
