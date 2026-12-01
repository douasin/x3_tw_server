"""人看的頁面用到的查詢與寫入。只回傳可以直接轉成 JSON 的資料。"""

import datetime as dt
import time

from novellib import book_import, font_supplement, setting, wallpaper, wallpaper_layout
from novellib.config import BUILD_TAG, COVERS_DIR, DASH_PIN, DB_PATH, PROCESS_STARTED_AT
from novellib.model import BookTab, DeviceTab, LibraryBookTab, ProgressTab, SettingTab, VolumeTab, WallpaperTab
from novellib.shelf import DEFAULT_READING_CODE, read_shelf_version
from novellib.sources import SOURCE_LABELS

TABLES = [BookTab, VolumeTab, DeviceTab, LibraryBookTab, ProgressTab, WallpaperTab, SettingTab]


def time_text(value):
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else None


def reading_position_of_book(book, volumes):
    """這本書在書架主人的閱讀記錄裡最後回報的那一筆；沒有任何回報時回 None。"""
    row = ProgressTab.objects.filter(reading_code=DEFAULT_READING_CODE,
                                     volume_path__in=[volume.path for volume in volumes]).order_by("-reported_at").first()
    if not row:
        return None
    volume = next(volume for volume in volumes if volume.path == row.volume_path)
    return {"readingCode": row.reading_code, "volumeTitle": volume.title, "spineIndex": row.spine_index,
            "pageIndex": row.page_index, "pageTotal": row.page_total, "reportedAt": time_text(row.reported_at)}


def book_to_dict(book):
    volumes = list(book.volumes.order_by("display_order", "id"))
    return {
        "id": book.id,
        "source": book.source,
        "sourceLabel": SOURCE_LABELS.get(book.source, book.source),
        "title": book.title,
        "author": book.author,
        "hasCover": bool(book.cover_path),
        "volumeCount": len(volumes),
        "volumes": [{"title": volume.title, "sizeBytes": volume.size_bytes} for volume in volumes],
        "sizeBytes": sum(volume.size_bytes for volume in volumes),
        "version": book.version,
        "lastChangedAt": time_text(book.last_changed_at),
        "reading": reading_position_of_book(book, volumes),
    }


def books():
    return {"books": [book_to_dict(book) for book in BookTab.objects.order_by("-last_changed_at", "-id")]}


def staged_imports():
    """收下來還沒確認的匯入檔。"""
    return {"staged": book_import.staged_files()}


def stage_import_file(file_name, staged_path):
    return book_import.describe_staged_file_or_remove_it(file_name, staged_path)


def confirm_import(staging_id, title, author, book_id):
    """把一個收下來的檔放進書架：book_id 是 None 時成為一本新書，否則成為那本書的一冊。"""
    book = book_import.add_staged_file_to_shelf_and_remove_it(
        staging_id, title.strip(), author.strip(), book_id, now_without_microseconds())
    return {"bookId": book.id, "title": book.title}


def cancel_import(staging_id):
    book_import.remove_staged_file(staging_id)
    return {"id": staging_id, "cancelled": True}


def delete_book(book_id):
    book_import.delete_book_and_its_files_and_bump_shelf_version(BookTab.objects.get(id=book_id))
    return {"bookId": book_id, "deleted": True}


def cover_file_path(book_id):
    """這本書的封面圖在磁碟上的位置；沒有這本書或沒有封面時丟 LookupError。"""
    book = BookTab.objects.filter(id=book_id).first()
    if not book or not book.cover_path:
        raise LookupError("no cover")
    return COVERS_DIR / book.cover_path


def devices():
    return [{"deviceCode": device.device_code, "libraryCode": device.library_code, "readingCode": device.reading_code,
             "lastSyncAt": time_text(device.last_sync_at), "firstSeenAt": time_text(device.created_at)}
            for device in DeviceTab.objects.order_by("-last_sync_at", "id")]


def state(now):
    """系統、各表筆數、裝置。"""
    return {
        "system": {
            "buildTag": BUILD_TAG,
            "now": time_text(now),
            "processStartedAt": time_text(PROCESS_STARTED_AT),
            "dbBytes": DB_PATH.stat().st_size if DB_PATH.exists() else 0,
            "shelfVersion": read_shelf_version(),
            "pinRequired": bool(DASH_PIN),
        },
        "tables": {table._meta.db_table: table.objects.count() for table in TABLES},
        "devices": devices(),
        "invoiceCarrier": setting.invoice_carrier(),
        "fontSupplements": font_supplements(),
    }


def font_supplements():
    """字型補充檔的現況：版本、補充檔裡有的字（字碼）、書裡用到但每套字型都沒有而補不了的字（字碼）。"""
    return {"version": font_supplement.supplements_version(), "codepoints": font_supplement.supplement_codepoints(),
            "unavailableCodepoints": font_supplement.unavailable_codepoints()}


def set_invoice_carrier(code):
    setting.set_invoice_carrier(code.strip().upper())
    return {"invoiceCarrier": setting.invoice_carrier()}


def wallpaper_to_dict(row):
    return {"id": row.id, "fileName": row.file_name, "title": row.title, "fitMode": row.fit_mode, "dithered": row.dithered,
            "sizeBytes": row.size_bytes, "version": row.content_version, "addedAt": time_text(row.created_at),
            "placement": row.placement}


def wallpapers():
    """桌布、桌布的配置，以及照配置裝置現在休眠會顯示什麼（用伺服器所在地的現在時間算）。"""
    return {"wallpapers": [wallpaper_to_dict(row) for row in WallpaperTab.objects.order_by("display_order", "id")],
            "fitModes": WallpaperTab.FitMode.values, "screen": [wallpaper.SCREEN_WIDTH, wallpaper.SCREEN_HEIGHT],
            "layout": wallpaper_layout.layout(), "shownNow": wallpaper_layout.shown_at(dt.datetime.now()),
            "sleepScreenModes": [{"value": value, "name": name, "showsWallpapers": value in wallpaper_layout.MODES_SHOWING_WALLPAPERS}
                                 for value, name in wallpaper_layout.SLEEP_SCREEN_MODES],
            "slotCount": wallpaper_layout.SLOT_COUNT, "slotStepMinutes": wallpaper_layout.STEP_MINUTES}


def set_wallpaper_layout(mode, sources, fixed, slots, transparent_tones):
    """存桌布的配置；不合規定時丟 ValueError。"""
    wallpaper_layout.store_layout_and_mark_changed(
        int(mode), [str(source) for source in sources], str(fixed), [[int(value) for value in slot] for slot in slots],
        int(transparent_tones), int(time.time()))
    return wallpaper_layout.layout()


def set_wallpaper_placement(wallpaper_id, placement):
    wallpaper_layout.set_placement_and_mark_layout_changed(WallpaperTab.objects.get(id=wallpaper_id), placement, int(time.time()))
    return {"id": wallpaper_id, "placement": placement}


def wallpaper_preview_path(wallpaper_id):
    """這張桌布的預覽圖在磁碟上的位置；沒有這張桌布時丟 LookupError。"""
    row = WallpaperTab.objects.filter(id=wallpaper_id).first()
    if not row:
        raise LookupError("no wallpaper")
    return wallpaper.preview_path_of(row)


def add_wallpaper(title, source_bytes, fit_mode, dithered):
    return wallpaper_to_dict(wallpaper.add_wallpaper(title, source_bytes, fit_mode, dithered))


def set_wallpaper_conversion(wallpaper_id, fit_mode, dithered):
    return wallpaper_to_dict(wallpaper.set_conversion_and_reconvert(WallpaperTab.objects.get(id=wallpaper_id), fit_mode, dithered))


def set_wallpaper_order(wallpaper_ids):
    """把桌布照 wallpaper_ids 的順序排列。清單要剛好是現有的每一張各一次，否則丟 ValueError。"""
    rows = {row.id: row for row in WallpaperTab.objects.all()}
    if len(wallpaper_ids) != len(rows) or set(wallpaper_ids) != set(rows):
        raise ValueError("順序清單和現有的桌布不一致，請重新整理頁面再排")
    for position, wallpaper_id in enumerate(wallpaper_ids, start=1):
        row = rows[wallpaper_id]
        if row.display_order != position:
            row.display_order = position
            row.save(update_fields=["display_order", "updated_at"])
    return {"ordered": len(wallpaper_ids)}


def delete_wallpaper(wallpaper_id):
    wallpaper.delete_wallpaper_and_its_files(WallpaperTab.objects.get(id=wallpaper_id))
    return {"id": wallpaper_id, "deleted": True}


def now_without_microseconds():
    return dt.datetime.now().replace(microsecond=0)
