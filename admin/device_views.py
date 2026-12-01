"""裝置介面的查詢與寫入。回應是純文字，一行一筆，欄位以單一空白分隔，可能含空白的欄位（書名）放在行尾。

行的種類：
  v1 <書架版本> <最後更新時間或 -> <書的數量> <桌布版本或 -> <手機條碼或 -> <別處的閱讀位置的版本或 -> <字型補充檔的版本或 ->   status 的唯一一行
  L <更新時間> <書的代號> <書名>                  latest：最近更新的書
  B <書的代號> <這本書的版本> <書檔數> <位置的稱呼法或 -> <書名>   books：書庫裡的一本書；稱呼法見 READING_DISPLAY_OF_SOURCE
  M <下一頁要帶的 after>                          books、帶 after 的 book：後面還有
  F <大小> <內容版本> <路徑>                      book：一個書檔，依顯示順序
  P <spine> <頁> <總頁> <文字位置或 -> <路徑>     book、positions：這台裝置所屬閱讀記錄的位置
  V <別處的閱讀位置的版本或 ->                    positions 的第一行：這份清單當下的版本
  W <大小> <內容版本> <檔名>                      wallpapers：一張桌布
  C <發呆門檻秒數> <一天從幾點開始> <伺服器時間比 UTC 快幾分鐘>   reading_time 的第一行：閱讀時間是照什麼算的
  S <秒數>                                        reading_time：這份閱讀記錄一共讀了幾秒
  D <YYYY-MM-DD> <秒數>                           reading_time：有閱讀的一天讀了幾秒（近 READING_TIME_SUMMARY_DAYS 天）
  H <星期，星期一是 0> <鐘點> <秒數>              reading_time：星期幾的幾點一共讀了幾秒（同一段日子）
  K <秒數> <書的資料夾或 ->                       reading_time：讀最多的書各讀了幾秒；- 是不知道哪本書
  O <位元組數>                                    reading_log：裝置的這個閱讀記錄檔已經收到第幾個位元組
  Y <大小> <內容版本> <字型>/<檔名>               font_supplements：一個字型補充檔
  E                                               清單結束
時間格式 YYYY-MM-DDTHH:MM:SS（臺北時間）。
"""

import datetime as dt
import hashlib
import re
import time

from django.db import transaction

from novellib import font_supplement, reading_time, schedule, setting, wallpaper, wallpaper_layout
from novellib.config import SHELF_DIR
from novellib.model import BookTab, DeviceTab, LibraryBookTab, ProgressTab, VolumeTab, WallpaperTab
from novellib.shelf import read_shelf_version

TIME_FORMAT = "%Y-%m-%dT%H:%M:%S"
POSITION_OFFSET_PATTERN = re.compile(r"^(?:\d+|-)$")
DEFAULT_LATEST_LIMIT = 10
DEFAULT_BOOKS_LIMIT = 20
DEFAULT_BOOK_FILES_LIMIT = 20
# 閱讀器怎麼稱呼一本書裡的位置，依來源而定；沒列的來源不給，閱讀器照它平常的頁數與百分比顯示。
#   chapter          章號跨檔連續，檔名「起始_結束」的起始數字是那個檔第一章的章號
#   volume_chapter   一個檔是一卷，卷號是檔名開頭的數字，章號在卷內從 1 算
READING_DISPLAY_OF_SOURCE = {}
MAX_LIMIT = 50
# 閱讀時間摘要給裝置近幾天的每日與時段合計（26 週），以及讀最多的幾本書
READING_TIME_SUMMARY_DAYS = 182
READING_TIME_TOP_BOOKS = 20
# 裝置交來的一段閱讀最多幾個間隔、一個間隔最多幾秒；超過的整個請求不收
MAX_GAPS_IN_STRETCH = 4000
MAX_GAP_SECONDS = 86400
UNKNOWN_BOOK_ID = 0


def get_or_register_device_and_mark_seen(device_code, now):
    device, _created = DeviceTab.objects.get_or_create(device_code=device_code)
    device.last_sync_at = now
    device.save(update_fields=["last_sync_at", "updated_at"])
    return device


def library_books(device):
    return BookTab.objects.filter(library_rows__library_code=device.library_code)


def status_lines(device):
    books = library_books(device)
    latest = books.exclude(last_changed_at=None).order_by("-last_changed_at").first()
    changed_at = latest.last_changed_at.strftime(TIME_FORMAT) if latest else "-"
    return [f"v1 {read_shelf_version()} {changed_at} {books.count()} {wallpapers_version()} {setting.invoice_carrier() or '-'} "
            f"{positions_from_elsewhere_version(device)} {font_supplement.supplements_version()}"]


def font_supplement_lines(family_names):
    """裝置說它有哪幾套閱讀字型，回這幾套的補充檔，每個一行 Y <大小> <內容版本> <字型>/<檔名>。伺服器不認得的字型略過。"""
    lines = []
    for family in family_names:
        if family not in font_supplement.FAMILIES:
            continue
        for path in font_supplement.supplement_files_of(family):
            lines.append(f"Y {path.stat().st_size} {hashlib.sha256(path.read_bytes()).hexdigest()[:16]} {family}/{path.name}")
    return lines + ["E"]


def font_supplement_file_path(family, file_name):
    """回傳這個補充檔在磁碟上的位置；不是伺服器產生的補充檔時丟 LookupError。"""
    if family in font_supplement.FAMILIES:
        for path in font_supplement.supplement_files_of(family):
            if path.name == file_name:
                return path
    raise LookupError("no such font supplement")


def position_line(row):
    offset = "-" if row.text_offset is None else row.text_offset
    return f"P {row.spine_index} {row.page_index} {row.page_total} {offset} {row.volume_path}"


def positions_from_elsewhere(device):
    """這台裝置所屬的閱讀記錄裡，最後不是由這台裝置回報、而且書在這台裝置書庫裡的位置，依路徑排序。"""
    paths = VolumeTab.objects.filter(book__library_rows__library_code=device.library_code).values_list("path", flat=True)
    return list(ProgressTab.objects.filter(reading_code=device.reading_code, volume_path__in=list(paths))
                .exclude(device_code=device.device_code).order_by("volume_path"))


def positions_from_elsewhere_version(device):
    """別處回報的閱讀位置這一組的版本：其中任何一筆新增、改變或被這台裝置自己的回報取代都會變；一筆都沒有時是 -。"""
    rows = positions_from_elsewhere(device)
    if not rows:
        return "-"
    return hashlib.sha256("\n".join(position_line(row) for row in rows).encode("utf-8")).hexdigest()[:8]


def positions_lines(device):
    """第一行 V <版本>，接著每筆別處回報的位置一行。"""
    return [f"V {positions_from_elsewhere_version(device)}"] + [position_line(row) for row in positions_from_elsewhere(device)] + ["E"]


def wallpapers_version():
    """桌布這一組的版本：任何一張新增、刪除、重新轉檔、排列順序變了，或桌布的配置改了都會變；一張都沒有時是 -。"""
    rows = list(WallpaperTab.objects.order_by("display_order", "id").values_list("file_name", "content_version"))
    if not rows:
        return "-"
    lines = [f"{name} {version}" for name, version in rows] + wallpaper_layout.device_lines()
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:8]


def latest_lines(device, limit):
    books = library_books(device).exclude(last_changed_at=None).order_by("-last_changed_at", "id")[:limit]
    return [f"L {book.last_changed_at.strftime(TIME_FORMAT)} {book.id} {book.title}" for book in books] + ["E"]


def books_lines(device, after, limit):
    books = list(library_books(device).filter(id__gt=after).order_by("id")[: limit + 1])
    lines = [f"B {book.id} {book.version} {book.volumes.count()} {READING_DISPLAY_OF_SOURCE.get(book.source, '-')} {book.title}"
             for book in books[:limit]]
    return lines + ([f"M {books[limit - 1].id}"] if len(books) > limit else ["E"])


def book_lines(device, book_id, after=None, limit=None):
    """這本書的書檔與它們的閱讀位置。after 是 None 時一次回全部；否則只回顯示順序裡第 after 個之後的 limit 個書檔
    （與這幾個書檔的閱讀位置），後面還有時以 M <下一頁要帶的 after> 結尾。
    這本書不在這台裝置的書庫裡時丟 LookupError。"""
    book = library_books(device).filter(id=book_id).first()
    if not book:
        raise LookupError("book not in this library")
    volumes = book.volumes.order_by("display_order", "id")
    more = False
    if after is None:
        volumes = list(volumes)
    else:
        page = list(volumes[after: after + limit + 1])
        more = len(page) > limit
        volumes = page[:limit]
    lines = [f"F {volume.size_bytes} {volume.content_version} {volume.path}" for volume in volumes]
    positions = ProgressTab.objects.filter(reading_code=device.reading_code, volume_path__in=[volume.path for volume in volumes])
    lines += [position_line(row) for row in positions.order_by("volume_path")]
    return lines + ([f"M {after + limit}"] if more else ["E"])


def volume_file_path(device, relative_path):
    """回傳這個書檔在磁碟上的位置；不是這台裝置書庫裡登記過的書檔時丟 LookupError。"""
    volume = VolumeTab.objects.filter(path=relative_path).first()
    if not volume or not LibraryBookTab.objects.filter(library_code=device.library_code, book=volume.book).exists():
        raise LookupError("volume not in this library")
    return SHELF_DIR / volume.path


def wallpaper_lines():
    """每張桌布一行 W <大小> <內容版本> <檔名>，依排列順序；接著是桌布的配置（novellib.wallpaper_layout 的那幾行）。"""
    rows = WallpaperTab.objects.order_by("display_order", "id")
    return [f"W {row.size_bytes} {row.content_version} {row.file_name}" for row in rows] + wallpaper_layout.device_lines() + ["E"]


def store_wallpaper_layout_lines(text):
    """裝置交來它的桌布配置，整份存成現在的配置；回傳（存了之後桌布這一組的版本, 配置存下的最後改動時間）。
    格式不對時丟 ValueError。"""
    wallpaper_layout.store_device_lines(text, int(time.time()))
    return wallpapers_version(), wallpaper_layout.layout()["changedAt"]


def wallpaper_file_path(file_name):
    """回傳這張桌布轉檔後的圖在磁碟上的位置；沒有登記過這個檔名時丟 LookupError。"""
    row = WallpaperTab.objects.filter(file_name=file_name).first()
    if not row:
        raise LookupError("no such wallpaper")
    return wallpaper.device_path_of(row)


def store_progress_lines_and_recompute_next_check_at(device, text, now):
    """每行 <spine> <頁> <總頁> <文字位置或 -> <路徑>；沒有文字位置那一欄的舊寫法 <spine> <頁> <總頁> <路徑> 也收。
    只收書架上登記過的路徑；回傳存了幾筆。格式不對時丟 ValueError。
    有回報的書依新的閱讀位置重算下次檢查時間。"""
    stored = 0
    reported_books = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        spine_index, page_index, page_total, rest = line.split(" ", 3)
        offset_text, separator, path = rest.partition(" ")
        if not separator or not POSITION_OFFSET_PATTERN.match(offset_text):
            # 舊寫法：第四欄起就是路徑（路徑的第一段是來源名，不會是數字或 -）
            offset_text, path = "-", rest
        values = {"spine_index": int(spine_index), "page_index": int(page_index), "page_total": int(page_total),
                  "text_offset": None if offset_text == "-" else int(offset_text),
                  "device_code": device.device_code, "reported_at": now}
        volume = VolumeTab.objects.filter(path=path).select_related("book").first()
        if not volume:
            continue
        ProgressTab.objects.update_or_create(reading_code=device.reading_code, volume_path=path, defaults=values)
        reported_books[volume.book.id] = volume.book
        stored += 1
    for book in reported_books.values():
        schedule.compute_and_store_next_check_at(book, now)
    return stored


class ReadingLogOutOfPlace(Exception):
    """裝置交來的那一批不是從伺服器收到的地方接下去的；expected_offset 是伺服器收到的地方。"""

    def __init__(self, expected_offset):
        super().__init__("reading log batch out of place")
        self.expected_offset = expected_offset


def reading_log_offset_of(device, log_id):
    """裝置的閱讀記錄檔 log_id 已經收到第幾個位元組；沒見過這個檔時是 0。"""
    return device.reading_log_offset if device.reading_log_id == log_id else 0


def store_reading_log_batch(device, log_id, start_offset, end_offset, text, now):
    """裝置交來閱讀記錄檔 log_id 的一批：檔案的第 start_offset 到 end_offset 個位元組裡的每一段閱讀，一行一段
        <第一次翻頁的 Unix 秒數> <之後每次翻頁和前一次隔幾秒，以逗號分隔；只翻了一次時是 -> <書檔的路徑>
    照和線上閱讀同一條規則計入這台裝置所屬閱讀記錄的閱讀時間（novellib.reading_time）。
    路徑不是書架上的書檔時，時間照算，記成不知道哪本書。
    認的是位置不是時間：這一批的起點要等於這個檔已經收到的地方，收下之後把那個地方推到這一批的結尾，
    兩件事在同一筆交易裡，所以同一批重送不會算兩次，裝置的時鐘怎麼變也不影響。
    起點對不上時丟 ReadingLogOutOfPlace。開始時間在現在之後一天以上的那幾段不計（裝置的時鐘不對）。
    回傳（計了幾段, 一共計入幾秒, 因為時間不對沒有計的有幾段）。格式不對時丟 ValueError。"""
    if not 0 <= start_offset < end_offset:
        raise ValueError("offsets out of range")
    idle_threshold_seconds = setting.reading_idle_threshold_seconds()
    stretches = []
    for line in text.splitlines():
        if not line.strip():
            continue
        start_text, gaps_text, path = line.split(" ", 2)
        gaps = [] if gaps_text == "-" else [int(gap) for gap in gaps_text.split(",")]
        if len(gaps) > MAX_GAPS_IN_STRETCH or any(not 0 <= gap <= MAX_GAP_SECONDS for gap in gaps):
            raise ValueError("gaps out of range")
        stretches.append((dt.datetime.fromtimestamp(int(start_text)), gaps, path))
    counted = 0
    counted_seconds = 0
    not_counted = 0
    # 一批裡幾乎都是同一本書：同一個路徑只查一次是哪本書
    book_id_of_path = {}
    # 整批一起寫進資料庫：計了哪幾段和「收到哪」要一致，而且每一筆各自落盤在慢的硬碟上很慢
    with transaction.atomic():
        current = DeviceTab.objects.select_for_update().get(id=device.id)
        expected_offset = reading_log_offset_of(current, log_id)
        if start_offset != expected_offset:
            raise ReadingLogOutOfPlace(expected_offset)
        for started_at, gaps, path in stretches:
            if started_at > now + dt.timedelta(days=1):
                not_counted += 1
                continue
            if path not in book_id_of_path:
                volume = VolumeTab.objects.filter(path=path).first()
                book_id_of_path[path] = volume.book_id if volume else UNKNOWN_BOOK_ID
            counted_seconds += reading_time.count_reading_time_of_stretch(
                device.reading_code, book_id_of_path[path], started_at, gaps, idle_threshold_seconds)
            counted += 1
        current.reading_log_id = log_id
        current.reading_log_offset = end_offset
        current.save(update_fields=["reading_log_id", "reading_log_offset", "updated_at"])
    return counted, counted_seconds, not_counted


def reading_time_lines(device, now):
    """這台裝置所屬閱讀記錄的閱讀時間摘要，給裝置畫統計用；各行的意思見檔案開頭。"""
    first_day_start = reading_time.day_start_of(now) - dt.timedelta(days=READING_TIME_SUMMARY_DAYS - 1)
    utc_offset_minutes = int(dt.datetime.now().astimezone().utcoffset().total_seconds() // 60)
    seconds_of_book = reading_time.seconds_per_book(device.reading_code)
    lines = [f"C {setting.reading_idle_threshold_seconds()} {reading_time.DAY_START_HOUR} {utc_offset_minutes}",
             f"S {sum(seconds_of_book.values())}"]
    lines += [f"D {day.isoformat()} {seconds}"
              for day, seconds in sorted(reading_time.seconds_per_day(device.reading_code, first_day_start).items())]
    lines += [f"H {weekday} {hour} {seconds}" for (weekday, hour), seconds in
              sorted(reading_time.seconds_per_weekday_and_hour(device.reading_code, first_day_start).items())]
    most_read = sorted(seconds_of_book.items(), key=lambda entry: entry[1], reverse=True)[:READING_TIME_TOP_BOOKS]
    for book_id, seconds in most_read:
        first_volume = VolumeTab.objects.filter(book_id=book_id).order_by("display_order", "id").first()
        folder = first_volume.path.rsplit("/", 1)[0] if first_volume else "-"
        lines.append(f"K {seconds} {folder}")
    return lines + ["E"]


def now_without_microseconds():
    return dt.datetime.now().replace(microsecond=0)
