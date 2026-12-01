"""桌布：把上傳的圖轉成裝置的格式（螢幕大小、四階灰、2-bit BMP），並保留原圖與一張預覽圖。

CLI：python -m novellib.wallpaper add <圖檔> [crop|fit] [dither|plain]
     python -m novellib.wallpaper list
"""

import hashlib
import io
import struct
import sys
from pathlib import Path

from novellib.config import WALLPAPERS_DIR
from novellib.sources import folder_name_from_title

# 裝置螢幕直向的像素數
SCREEN_WIDTH = 528
SCREEN_HEIGHT = 792
GREY_LEVELS = (0, 85, 170, 255)
FIT_CROP, FIT_FIT = "crop", "fit"
DEVICE_SUFFIX = ".bmp"
PREVIEW_SUFFIX = ".png"
ACCEPTED_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".webp", ".gif")
ORIGINAL_DIR = WALLPAPERS_DIR / "original"
DEVICE_DIR = WALLPAPERS_DIR / "device"
PREVIEW_DIR = WALLPAPERS_DIR / "preview"


def four_grey_image(source_bytes, fit_mode, dithered):
    """回傳螢幕大小、只含四階灰的灰階圖。crop 為裁切填滿，fit 為完整顯示、空白處補白。
    dithered 為 True 時用誤差擴散模擬中間的深淺，否則每個像素取最接近的一階。"""
    from PIL import Image, ImageOps

    image = ImageOps.exif_transpose(Image.open(io.BytesIO(source_bytes))).convert("RGBA")
    flattened = Image.new("RGBA", image.size, (255, 255, 255, 255))
    flattened.alpha_composite(image)
    grey = flattened.convert("L")
    size = (SCREEN_WIDTH, SCREEN_HEIGHT)
    if fit_mode == FIT_CROP:
        grey = ImageOps.fit(grey, size, Image.Resampling.LANCZOS)
    else:
        grey = ImageOps.pad(grey, size, Image.Resampling.LANCZOS, color=255)
    palette = Image.new("P", (1, 1))
    palette.putpalette([channel for level in GREY_LEVELS for channel in (level, level, level)])
    dither = Image.Dither.FLOYDSTEINBERG if dithered else Image.Dither.NONE
    return grey.convert("RGB").quantize(palette=palette, dither=dither).convert("L")


def four_grey_bmp_bytes(image):
    """把只含四階灰的灰階圖寫成不壓縮的 2-bit BMP（4 色調色盤）。"""
    width, height = image.size
    row_bytes = (width * 2 + 31) // 32 * 4
    index_of = {level: index for index, level in enumerate(GREY_LEVELS)}
    pixels = image.tobytes()
    rows = []
    for y in range(height - 1, -1, -1):
        row = bytearray(row_bytes)
        for x in range(width):
            row[x >> 2] |= index_of[pixels[y * width + x]] << (6 - (x & 3) * 2)
        rows.append(bytes(row))
    palette = b"".join(bytes((level, level, level, 0)) for level in GREY_LEVELS)
    offset = 14 + 40 + len(palette)
    header = struct.pack("<2sIHHI", b"BM", offset + row_bytes * height, 0, 0, offset)
    info = struct.pack("<IiiHHIIiiII", 40, width, height, 1, 2, 0, row_bytes * height, 2835, 2835, len(GREY_LEVELS), 0)
    return header + info + palette + b"".join(rows)


def original_path_of(wallpaper):
    return ORIGINAL_DIR / f"{wallpaper.id}{wallpaper.original_suffix}"


def device_path_of(wallpaper):
    return DEVICE_DIR / wallpaper.file_name


def preview_path_of(wallpaper):
    return PREVIEW_DIR / f"{wallpaper.id}{PREVIEW_SUFFIX}"


def unused_file_name(title):
    """由原檔名產生裝置上的檔名：空白換底線、去掉不允許的字元；已經有同名的就在後面加編號。"""
    from novellib.model import WallpaperTab

    stem = folder_name_from_title(Path(title).stem) or "wallpaper"
    candidate, number = f"{stem}{DEVICE_SUFFIX}", 1
    while WallpaperTab.objects.filter(file_name=candidate).exists():
        number += 1
        candidate = f"{stem}_{number}{DEVICE_SUFFIX}"
    return candidate


def write_device_and_preview_files_and_store_version(wallpaper, source_bytes):
    """依這張桌布目前的轉檔方式產生裝置用的圖與預覽圖，並把大小與內容版本存回這一列。"""
    image = four_grey_image(source_bytes, wallpaper.fit_mode, wallpaper.dithered)
    body = four_grey_bmp_bytes(image)
    for folder in (DEVICE_DIR, PREVIEW_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    device_path_of(wallpaper).write_bytes(body)
    image.save(preview_path_of(wallpaper))
    wallpaper.size_bytes = len(body)
    wallpaper.content_version = hashlib.sha256(body).hexdigest()[:16]
    wallpaper.save(update_fields=["size_bytes", "content_version", "updated_at"])


def add_wallpaper(title, source_bytes, fit_mode, dithered):
    """存下原圖、轉檔並登記一張新桌布。不是可接受的圖檔時丟 ValueError。"""
    from PIL import UnidentifiedImageError

    from novellib.model import WallpaperTab

    suffix = Path(title).suffix.lower()
    if suffix not in ACCEPTED_SUFFIXES:
        raise ValueError(f"不支援的檔案類型：{suffix or '沒有副檔名'}（可用 {' '.join(ACCEPTED_SUFFIXES)}）")
    if fit_mode not in WallpaperTab.FitMode.values:
        raise ValueError(f"未知的縮放方式：{fit_mode}")
    try:
        four_grey_image(source_bytes, fit_mode, dithered)
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"讀不出這張圖：{exc}") from None
    last = WallpaperTab.objects.order_by("-display_order").first()
    wallpaper = WallpaperTab.objects.create(
        file_name=unused_file_name(title), title=title[:128], original_suffix=suffix, fit_mode=fit_mode, dithered=dithered,
        size_bytes=0, content_version="", display_order=(last.display_order + 1) if last else 1)
    ORIGINAL_DIR.mkdir(parents=True, exist_ok=True)
    original_path_of(wallpaper).write_bytes(source_bytes)
    write_device_and_preview_files_and_store_version(wallpaper, source_bytes)
    return wallpaper


def set_conversion_and_reconvert(wallpaper, fit_mode, dithered):
    """改這張桌布的轉檔方式，從原圖重新轉一次。"""
    if fit_mode not in wallpaper.FitMode.values:
        raise ValueError(f"未知的縮放方式：{fit_mode}")
    wallpaper.fit_mode = fit_mode
    wallpaper.dithered = dithered
    wallpaper.save(update_fields=["fit_mode", "dithered", "updated_at"])
    write_device_and_preview_files_and_store_version(wallpaper, original_path_of(wallpaper).read_bytes())
    return wallpaper


def delete_wallpaper_and_its_files(wallpaper):
    for path in (original_path_of(wallpaper), device_path_of(wallpaper), preview_path_of(wallpaper)):
        path.unlink(missing_ok=True)
    wallpaper.delete()


def main(argv):
    from novellib.db import create_tables_from_sql, setup_django

    setup_django()
    create_tables_from_sql()
    from novellib.model import WallpaperTab

    if argv and argv[0] == "add" and len(argv) in (2, 3, 4):
        source = Path(argv[1])
        wallpaper = add_wallpaper(source.name, source.read_bytes(), argv[2] if len(argv) > 2 else FIT_CROP,
                                  not (len(argv) > 3 and argv[3] == "plain"))
        print(f"wallpaper {wallpaper.id} {wallpaper.file_name}: {wallpaper.size_bytes} bytes, version {wallpaper.content_version}")
    elif argv == ["list"]:
        for wallpaper in WallpaperTab.objects.order_by("id"):
            print(f"wallpaper {wallpaper.id} {wallpaper.file_name} {wallpaper.fit_mode} dithered={wallpaper.dithered} "
                  f"{wallpaper.size_bytes} bytes version {wallpaper.content_version}")
    else:
        raise SystemExit("用法：python -m novellib.wallpaper add <圖檔> [crop|fit] [dither|plain] | list")


if __name__ == "__main__":
    main(sys.argv[1:])
