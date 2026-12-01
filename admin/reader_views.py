"""線上閱讀用到的查詢與寫入：用戶的管理，以及一位讀者看得到的書架。只回傳可以直接轉成 JSON 的資料。

讀者有兩種：書架的主人（閱讀記錄和裝置共用 DEFAULT_READING_CODE，看得到全部的書），
以及主人建立的用戶（各自一份閱讀記錄，看得到沒被隱藏的書）。
"""

import datetime as dt
import secrets
from dataclasses import dataclass

from django.db import transaction

from novellib import epub_reading, reading_limit, reading_time, schedule, setting
from novellib.config import SHELF_DIR
from novellib.model import BookmarkTab, BookTab, ProgressTab, UserHiddenBookTab, UserTab, VolumeTab
from novellib.shelf import DEFAULT_READING_CODE
from novellib.sources import SOURCE_LABELS

TIME_FORMAT = "%Y-%m-%d %H:%M:%S"
OWNER_NAME = "我"
# 線上閱讀回報位置時填在 progress_tab.device_code 的值
WEB_DEVICE_CODE = "web"
# 線上閱讀把章內的位置存成「第幾頁／總頁數」：總頁數固定用這個數，頁數是比例乘上它
WEB_PAGE_TOTAL = 10000
# 圖在讀者介面底下的網址前綴，後面接書檔編號與圖在書檔裡的路徑
IMAGE_URL_PREFIX = "image/"
EXCERPT_MAX_LENGTH = 120
# 管理頁上「近幾天讀了多久」算幾天（含今天）
READING_SUMMARY_DAYS = 7
# 閱讀統計的頁面看近幾天的每日與時段合計（53 週，日曆熱度圖放得下一整年）
READING_TIME_PAGE_DAYS = 371
# 離線時讀的一段閱讀最多幾個間隔、一個間隔最多幾秒；超過的整個請求不收
MAX_GAPS_IN_OFFLINE_STRETCH = 4000
MAX_OFFLINE_GAP_SECONDS = 86400
SEARCH_QUERY_MIN_LENGTH = 2
SEARCH_RESULT_LIMIT = 100
# 搜尋結果裡，找到的字前後各帶這麼多個字
SEARCH_CONTEXT_LENGTH = 18
LINK_CODE_BYTES = 16
NAME_MAX_LENGTH = 64


@dataclass(frozen=True)
class Reader:
    """一位讀者：顯示的名字、閱讀位置記在哪一份、看不到哪些書，以及他是哪一位用戶（書架主人是 None）。"""

    name: str
    reading_code: str
    hidden_book_ids: frozenset
    user_id: int | None = None


def time_text(value):
    return value.strftime(TIME_FORMAT) if value else None


def owner():
    return Reader(OWNER_NAME, DEFAULT_READING_CODE, frozenset())


def reader_of_link_code_and_mark_seen(link_code, now):
    """回傳這段連結代表的用戶並記下這次來訪的時間；沒有這段連結或用戶已停用時丟 LookupError。"""
    user = UserTab.objects.filter(link_code=link_code, enabled=True).first()
    if not user:
        raise LookupError("no such user")
    user.last_seen_at = now
    user.save(update_fields=["last_seen_at", "updated_at"])
    return Reader(user.name, user.reading_code, frozenset(user.hidden_rows.values_list("book_id", flat=True)), user.id)


def new_link_code():
    return secrets.token_hex(LINK_CODE_BYTES)


def limit_status_for_page(user, status):
    """把 reading_limit.status_of 的結果換成頁面用的樣子：鎖到什麼時候改成毫秒時間戳與用戶當地的「時:分」。"""
    if not status["enabled"]:
        return status
    until = status["until"]
    return {**status, "until": None if until is None else int(until.timestamp() * 1000),
            "untilText": None if until is None else reading_limit.in_user_zone(until, reading_limit.settings_of(user)).strftime("%H:%M")}


def limit_status_of_reader(reader, now):
    """這位讀者現在的閱讀時間限制狀況（頁面用的樣子）；書架主人沒有限制。"""
    if reader.user_id is None:
        return {"enabled": False}
    user = UserTab.objects.get(id=reader.user_id)
    return limit_status_for_page(user, reading_limit.status_of(user, now))


def use_one_extension(reader, now):
    """這位讀者用掉今天的一次延長。書架主人、沒被鎖住或次數用完時丟 ValueError。"""
    if reader.user_id is None:
        raise ValueError("沒有啟用限制")
    user = UserTab.objects.get(id=reader.user_id)
    return limit_status_for_page(user, reading_limit.use_one_extension(user, now))


def set_user_limit_settings(user_id, values):
    """存一位用戶的閱讀時間限制設定。有一項不合規定就丟 ValueError。"""
    user = UserTab.objects.get(id=user_id)
    reading_limit.store_settings(user, values)
    return user_to_dict(user, BookTab.objects.count())


def user_to_dict(user, book_count):
    hidden_book_ids = sorted(user.hidden_rows.values_list("book_id", flat=True))
    last_read = ProgressTab.objects.filter(reading_code=user.reading_code).order_by("-reported_at").first()
    now = dt.datetime.now()
    today = reading_time.day_start_of(now)
    return {"id": user.id, "name": user.name, "linkCode": user.link_code, "enabled": user.enabled,
            "hiddenBookIds": hidden_book_ids, "visibleBookCount": book_count - len(hidden_book_ids),
            "readingSecondsToday": reading_time.seconds_between(user.reading_code, today, now + dt.timedelta(days=1)),
            "readingSecondsLastWeek": reading_time.seconds_between(
                user.reading_code, today - dt.timedelta(days=READING_SUMMARY_DAYS - 1), now + dt.timedelta(days=1)),
            "limitSettings": reading_limit.settings_of(user),
            "limitStatus": limit_status_for_page(user, reading_limit.status_of(user, now)),
            "lastSeenAt": time_text(user.last_seen_at), "lastReadAt": time_text(last_read.reported_at if last_read else None),
            "createdAt": time_text(user.created_at)}


def users():
    book_count = BookTab.objects.count()
    return {"users": [user_to_dict(user, book_count) for user in UserTab.objects.order_by("id")]}


def create_user(name):
    """建立一位用戶，每本書都看得到。名字空白或太長時丟 ValueError。"""
    name = name.strip()
    if not name or len(name) > NAME_MAX_LENGTH:
        raise ValueError(f"名字要 1 到 {NAME_MAX_LENGTH} 個字")
    user = UserTab.objects.create(name=name, link_code=new_link_code(), reading_code=f"pending-{secrets.token_hex(8)}")
    user.reading_code = f"user-{user.id}"
    user.save(update_fields=["reading_code", "updated_at"])
    return user_to_dict(user, BookTab.objects.count())


def set_user_enabled(user_id, enabled):
    user = UserTab.objects.get(id=user_id)
    user.enabled = enabled
    user.save(update_fields=["enabled", "updated_at"])
    return user_to_dict(user, BookTab.objects.count())


def replace_user_link_code(user_id):
    """換一段新的連結；舊的連結從此失效。"""
    user = UserTab.objects.get(id=user_id)
    user.link_code = new_link_code()
    user.save(update_fields=["link_code", "updated_at"])
    return user_to_dict(user, BookTab.objects.count())


def set_user_book_visible(user_id, book_id, visible):
    user = UserTab.objects.get(id=user_id)
    book = BookTab.objects.get(id=book_id)
    if visible:
        UserHiddenBookTab.objects.filter(user=user, book=book).delete()
    else:
        UserHiddenBookTab.objects.get_or_create(user=user, book=book)
    return user_to_dict(user, BookTab.objects.count())


def visible_books(reader):
    return BookTab.objects.exclude(id__in=reader.hidden_book_ids)


def shelf_book_to_dict(book, volumes, last_position):
    last_volume = next((volume for volume in volumes if last_position and volume.path == last_position.volume_path), None)
    return {"id": book.id, "title": book.title, "author": book.author, "sourceLabel": SOURCE_LABELS.get(book.source, book.source),
            "hasCover": bool(book.cover_path), "volumeCount": len(volumes),
            "lastReadAt": time_text(last_position.reported_at if last_position else None),
            "lastReadVolumeTitle": last_volume.title if last_volume else None,
            "lastChangedAt": time_text(book.last_changed_at)}


def shelf(reader, now):
    """這位讀者看得到、而且已經有書檔的書：讀過的在前，最近讀的最前面；沒讀過的在後，最近更新的在前。"""
    read_books = []
    unread_books = []
    for book in visible_books(reader):
        volumes = list(book.volumes.order_by("display_order", "id"))
        if not volumes:
            continue
        last_position = ProgressTab.objects.filter(
            reading_code=reader.reading_code, volume_path__in=[volume.path for volume in volumes]).order_by("-reported_at").first()
        (read_books if last_position else unread_books).append((book, volumes, last_position))
    read_books.sort(key=lambda entry: entry[2].reported_at, reverse=True)
    unread_books.sort(key=lambda entry: (entry[0].last_changed_at is not None, entry[0].last_changed_at, entry[0].id), reverse=True)
    return {"readerName": reader.name, "offline": offline_reading_rules_of(reader, now),
            "books": [shelf_book_to_dict(book, volumes, last_position) for book, volumes, last_position in read_books + unread_books]}


def offline_reading_rules_of(reader, now):
    """這位讀者離線閱讀的規則，給書架頁與 service worker 在沒有網路時自己判斷：
      limited      有沒有啟用閱讀時間限制。沒有網路時伺服器算不到閱讀時間，所以有限制的讀者只有飛機日可以離線讀
      flightDays   今天與之後的飛機日（讀者當地的日期 YYYY-MM-DD）；沒有限制時是空的
      timezone     飛機日是照哪個時區算的；沒有限制時是 None
      downloadDaysAhead  有限制的讀者從飛機日的前幾天起可以先把書下載好"""
    rules = {"limited": False, "flightDays": [], "timezone": None,
             "downloadDaysAhead": reading_limit.FLIGHT_DOWNLOAD_DAYS_AHEAD}
    if reader.user_id is None:
        return rules
    settings = reading_limit.settings_of(UserTab.objects.get(id=reader.user_id))
    if not settings["enabled"]:
        return rules
    return {**rules, "limited": True, "flightDays": reading_limit.flight_days_not_past(now, settings),
            "timezone": settings["timezone"]}


def cover_file_path(reader, book_id):
    """這位讀者看得到的一本書的封面圖位置；看不到這本書或沒有封面時丟 LookupError。"""
    from novellib.config import COVERS_DIR

    book = visible_books(reader).filter(id=book_id).first()
    if not book or not book.cover_path:
        raise LookupError("no cover")
    return COVERS_DIR / book.cover_path


def fraction_of(position):
    """閱讀位置在它那個 spine 項目裡的比例，0 到 1 之間（不含 1）。"""
    if position.page_total <= 0:
        return 0.0
    return min(position.page_index / position.page_total, 0.9999)


def visible_volume(reader, volume_id):
    """這位讀者看得到的一個書檔；沒有這個書檔或它的書被隱藏時丟 LookupError。"""
    volume = VolumeTab.objects.filter(id=volume_id).select_related("book").first()
    if not volume or volume.book_id in reader.hidden_book_ids:
        raise LookupError("no such volume")
    return volume


def book_for_reading(reader, book_id, now):
    """一本書的各冊、各冊的章、這位讀者最後讀到的位置，以及他現在的閱讀時間限制狀況。看不到這本書時丟 LookupError。"""
    book = visible_books(reader).filter(id=book_id).first()
    if not book:
        raise LookupError("no such book")
    volumes = list(book.volumes.order_by("display_order", "id"))
    volume_of_path = {volume.path: volume for volume in volumes}
    last_position = ProgressTab.objects.filter(
        reading_code=reader.reading_code, volume_path__in=list(volume_of_path)).order_by("-reported_at").first()
    volume_dicts = []
    for volume in volumes:
        spine = epub_reading.spine_of_volume(str(SHELF_DIR / volume.path), volume.content_version)
        volume_dicts.append({"id": volume.id, "title": volume.title, "spineCount": len(spine),
                             "chapters": [{"spine": index, "title": title} for index, (_path, title) in enumerate(spine) if title]})
    position = None
    if last_position:
        position = {"volumeId": volume_of_path[last_position.volume_path].id, "spine": last_position.spine_index,
                    "fraction": fraction_of(last_position), "textOffset": last_position.text_offset,
                    "reportedAt": time_text(last_position.reported_at)}
    return {"id": book.id, "title": book.title, "author": book.author, "readerName": reader.name, "volumes": volume_dicts,
            "position": position, "limit": limit_status_of_reader(reader, now)}


def chapter(reader, volume_id, spine_index, now):
    """一個 spine 項目的內文。看不到這個書檔或沒有這個編號時丟 LookupError；
    這位讀者現在被閱讀時間限制鎖住時丟 reading_limit.ReadingLocked（帶頁面用的狀況）。"""
    limit = limit_status_of_reader(reader, now)
    if limit.get("locked"):
        raise reading_limit.ReadingLocked(limit)
    volume = visible_volume(reader, volume_id)
    return {"volumeId": volume.id, "spine": spine_index,
            "html": epub_reading.spine_item_html(str(SHELF_DIR / volume.path), volume.content_version, spine_index,
                                                 f"{IMAGE_URL_PREFIX}{volume.id}/")}


def image(reader, volume_id, name):
    """書檔裡的一張圖：回傳 (內容, 媒體類型)。看不到這個書檔或沒有這張圖時丟 LookupError。"""
    return epub_reading.image_in_volume(str(SHELF_DIR / visible_volume(reader, volume_id).path), name)


def store_position_and_count_reading_time_and_update_limit_and_recompute_owner_schedule(
        reader, volume_id, spine_index, fraction, text_offset, now):
    """記下這位讀者在這個書檔讀到哪；text_offset 是那一頁第一個字是第幾個字，不知道時給 None。
    這一次存檔當作讀者有在讀的訊號，計入他的閱讀時間；讀者是用戶時另外更新他的閱讀時間限制。
    讀者是書架主人時，這本書依新的位置重算下次檢查時間。
    回傳裡的 limit 是之後的閱讀時間限制狀況（頁面用的樣子）。
    看不到這個書檔時丟 LookupError；數值不對時丟 ValueError。"""
    volume = visible_volume(reader, volume_id)
    spine_count = len(epub_reading.spine_of_volume(str(SHELF_DIR / volume.path), volume.content_version))
    if not 0 <= spine_index < spine_count or not 0 <= fraction <= 1 or (text_offset is not None and text_offset < 0):
        raise ValueError("position out of range")
    ProgressTab.objects.update_or_create(
        reading_code=reader.reading_code, volume_path=volume.path,
        defaults={"spine_index": spine_index, "page_index": min(round(fraction * WEB_PAGE_TOTAL), WEB_PAGE_TOTAL - 1),
                  "page_total": WEB_PAGE_TOTAL, "text_offset": text_offset, "device_code": WEB_DEVICE_CODE, "reported_at": now})
    limit = {"enabled": False}
    if reader.user_id is not None:
        user = UserTab.objects.get(id=reader.user_id)
        limit = limit_status_for_page(user, reading_limit.count_reading_time_and_update_limit_state(user, now, volume.book_id))
    else:
        reading_time.count_owner_reading_time_and_mark_activity(
            reader.reading_code, now, setting.reading_idle_threshold_seconds(), volume.book_id)
    if reader.reading_code == DEFAULT_READING_CODE:
        schedule.compute_and_store_next_check_at(volume.book, now)
    return {"stored": True, "limit": limit}


def store_offline_reading_stretches(reader, stretches, now):
    """讀者離線時讀的時間，連上網之後補交：stretches 的每一項是一段閱讀
        {"volumeId": 哪個書檔, "start": 第一次存位置的 Unix 秒數, "gaps": [之後每次存位置和前一次隔幾秒, …]}
    照和線上閱讀同一條規則計入這位讀者的閱讀時間（發呆門檻用他自己的；書架主人用全站的預設）；不動閱讀時間限制的狀態。
    開始時間不比這位讀者上次交來的晚的不收（重送的）；在現在之後一天以上的不收（裝置的時鐘不對）；看不到的書檔不收。
    回傳 {"accepted": 收了幾段, "seconds": 一共計入幾秒}。格式不對時丟 ValueError。"""
    idle_threshold_seconds = setting.reading_idle_threshold_seconds()
    if reader.user_id is not None:
        idle_threshold_seconds = reading_limit.idle_seconds_of(reading_limit.settings_of(UserTab.objects.get(id=reader.user_id)))
    parsed = []
    if not isinstance(stretches, list) or any(not isinstance(stretch, dict) for stretch in stretches):
        raise ValueError("stretches must be a list of stretches")
    for stretch in stretches:
        gaps = stretch.get("gaps")
        if (not isinstance(gaps, list) or len(gaps) > MAX_GAPS_IN_OFFLINE_STRETCH
                or any(isinstance(gap, bool) or not isinstance(gap, int) or not 0 <= gap <= MAX_OFFLINE_GAP_SECONDS for gap in gaps)):
            raise ValueError("gaps out of range")
        parsed.append((dt.datetime.fromtimestamp(int(stretch.get("start"))), gaps, int(stretch.get("volumeId"))))
    reported_until_text = setting.offline_reading_reported_until(reader.reading_code)
    reported_until = dt.datetime.fromisoformat(reported_until_text) if reported_until_text else None
    accepted = 0
    counted_seconds = 0
    # 整份一起寫進資料庫：收了哪幾段和「交到哪」要一致，而且每一筆各自落盤在慢的硬碟上很慢
    with transaction.atomic():
        for started_at, gaps, volume_id in sorted(parsed, key=lambda entry: entry[0]):
            if (reported_until and started_at <= reported_until) or started_at > now + dt.timedelta(days=1):
                continue
            volume = VolumeTab.objects.filter(id=volume_id).first()
            if not volume or volume.book_id not in set(visible_books(reader).values_list("id", flat=True)):
                continue
            counted_seconds += reading_time.count_reading_time_of_stretch(
                reader.reading_code, volume.book_id, started_at, gaps, idle_threshold_seconds)
            reported_until = started_at
            accepted += 1
        if accepted:
            setting.set_offline_reading_reported_until(reader.reading_code, reported_until.isoformat())
    return {"accepted": accepted, "seconds": counted_seconds}


def reading_time_summary_of_reading_code(reading_code, now):
    """一份閱讀記錄的閱讀時間摘要，給頁面畫統計用：
      idleSeconds          發呆門檻（全站的預設）
      todaySeconds、weekSeconds（本週一起）、monthSeconds（本月 1 日起）、totalSeconds（全部）
      daysInARow           連續有閱讀的天數，算到今天；今天還沒讀時算到昨天
      days                 近 READING_TIME_PAGE_DAYS 天，由舊到新，每天 {date, seconds}；一天的起點見 reading_time.DAY_START_HOUR
      weekdayHours         同一段日子裡星期幾的幾點各讀了幾秒：7 列（星期一在前）各 24 個數
      books                每本書讀了幾秒，由多到少，{title, seconds}；不知道哪本書的 title 是 None"""
    today = reading_time.day_start_of(now).date()
    first_day_start = reading_time.day_start_of(now) - dt.timedelta(days=READING_TIME_PAGE_DAYS - 1)
    seconds_of_day = reading_time.seconds_per_day(reading_code, first_day_start)
    days = [today - dt.timedelta(days=days_ago) for days_ago in range(READING_TIME_PAGE_DAYS - 1, -1, -1)]
    days_in_a_row = 0
    for day in reversed(days if seconds_of_day.get(today) else days[:-1]):
        if not seconds_of_day.get(day):
            break
        days_in_a_row += 1
    seconds_of_slot = reading_time.seconds_per_weekday_and_hour(reading_code, first_day_start)
    seconds_of_book = reading_time.seconds_per_book(reading_code)
    title_of_book = dict(BookTab.objects.filter(id__in=list(seconds_of_book)).values_list("id", "title"))
    return {
        "idleSeconds": setting.reading_idle_threshold_seconds(),
        "todaySeconds": seconds_of_day.get(today, 0),
        "weekSeconds": sum(seconds_of_day.get(day, 0) for day in days[-(today.weekday() + 1):]),
        "monthSeconds": sum(seconds for day, seconds in seconds_of_day.items() if (day.year, day.month) == (today.year, today.month)),
        "totalSeconds": sum(seconds_of_book.values()),
        "daysInARow": days_in_a_row,
        "days": [{"date": day.isoformat(), "seconds": seconds_of_day.get(day, 0)} for day in days],
        "weekdayHours": [[seconds_of_slot.get((weekday, hour), 0) for hour in range(24)] for weekday in range(7)],
        "books": [{"title": title_of_book.get(book_id), "seconds": seconds}
                  for book_id, seconds in sorted(seconds_of_book.items(), key=lambda entry: entry[1], reverse=True)],
    }


def reading_time_summary_of_reader(reader, now):
    return reading_time_summary_of_reading_code(reader.reading_code, now)


def reading_time_summary_of_user(user_id, now):
    """管理頁看一位用戶的閱讀時間摘要；沒有這位用戶時丟 LookupError。"""
    user = UserTab.objects.filter(id=user_id).first()
    if not user:
        raise LookupError("no such user")
    return reading_time_summary_of_reading_code(user.reading_code, now)


def chapter_title_at(spine, spine_index):
    """這個 spine 項目所在的章名：它自己的，或它前面最近一個有章名的項目的；都沒有時是空字串。"""
    return next((title for _path, title in reversed(spine[:spine_index + 1]) if title), "")


def bookmarks(reader, book_id):
    """這位讀者在這本書的書籤，依書裡的先後。看不到這本書時丟 LookupError。"""
    book = visible_books(reader).filter(id=book_id).first()
    if not book:
        raise LookupError("no such book")
    volumes = list(book.volumes.order_by("display_order", "id"))
    order_of_path = {volume.path: index for index, volume in enumerate(volumes)}
    rows = sorted(BookmarkTab.objects.filter(reading_code=reader.reading_code, volume_path__in=list(order_of_path)),
                  key=lambda row: (order_of_path[row.volume_path], row.spine_index, row.page_index, row.id))
    result = []
    for row in rows:
        volume = volumes[order_of_path[row.volume_path]]
        spine = epub_reading.spine_of_volume(str(SHELF_DIR / volume.path), volume.content_version)
        result.append({"id": row.id, "volumeId": volume.id, "volumeTitle": volume.title, "spine": row.spine_index,
                       "chapterTitle": chapter_title_at(spine, row.spine_index), "fraction": fraction_of(row),
                       "excerpt": row.excerpt, "createdAt": time_text(row.created_at)})
    return {"bookmarks": result}


def add_bookmark(reader, volume_id, spine_index, fraction, excerpt):
    """在這個位置加一個書籤。看不到這個書檔時丟 LookupError；數值不對時丟 ValueError。"""
    volume = visible_volume(reader, volume_id)
    spine_count = len(epub_reading.spine_of_volume(str(SHELF_DIR / volume.path), volume.content_version))
    if not 0 <= spine_index < spine_count or not 0 <= fraction <= 1:
        raise ValueError("position out of range")
    row = BookmarkTab.objects.create(
        reading_code=reader.reading_code, volume_path=volume.path, spine_index=spine_index,
        page_index=min(round(fraction * WEB_PAGE_TOTAL), WEB_PAGE_TOTAL - 1), page_total=WEB_PAGE_TOTAL,
        excerpt=" ".join(excerpt.split())[:EXCERPT_MAX_LENGTH])
    return {"id": row.id}


def delete_bookmark(reader, bookmark_id):
    """刪掉這位讀者自己的一個書籤；不是他的或沒有這個書籤時丟 LookupError。"""
    deleted, _details = BookmarkTab.objects.filter(id=bookmark_id, reading_code=reader.reading_code).delete()
    if not deleted:
        raise LookupError("no such bookmark")
    return {"deleted": True}


def search(reader, book_id, query):
    """在這本書的內文裡找 query，依書裡的先後回傳，最多 SEARCH_RESULT_LIMIT 筆。
    每筆帶它在第幾冊、第幾個 spine 項目、是那一項裡的第幾次出現（從 0 起算，只算落在同一段文字裡的），
    以及前後各一小段文字。看不到這本書時丟 LookupError；query 太短時丟 ValueError。"""
    book = visible_books(reader).filter(id=book_id).first()
    if not book:
        raise LookupError("no such book")
    query = query.strip()
    if len(query) < SEARCH_QUERY_MIN_LENGTH:
        raise ValueError(f"至少要 {SEARCH_QUERY_MIN_LENGTH} 個字")
    results = []
    truncated = False
    for volume in book.volumes.order_by("display_order", "id"):
        path = str(SHELF_DIR / volume.path)
        spine = epub_reading.spine_of_volume(path, volume.content_version)
        for spine_index, runs in enumerate(epub_reading.text_runs_of_volume(path, volume.content_version)):
            item_length = sum(len(run) for run in runs)
            offset_of_run = 0
            occurrence = 0
            for run in runs:
                found = run.find(query)
                while found >= 0:
                    if len(results) >= SEARCH_RESULT_LIMIT:
                        truncated = True
                        break
                    results.append({
                        "volumeId": volume.id, "volumeTitle": volume.title, "spine": spine_index,
                        "chapterTitle": chapter_title_at(spine, spine_index), "occurrence": occurrence,
                        "fraction": min((offset_of_run + found) / max(1, item_length), 0.9999),
                        "before": run[max(0, found - SEARCH_CONTEXT_LENGTH):found],
                        "after": run[found + len(query):found + len(query) + SEARCH_CONTEXT_LENGTH]})
                    occurrence += 1
                    found = run.find(query, found + len(query))
                offset_of_run += len(run)
            if truncated:
                break
        if truncated:
            break
    return {"query": query, "results": results, "truncated": truncated}
