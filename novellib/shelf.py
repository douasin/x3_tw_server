"""書架索引：把書架資料夾裡的書檔登記進 book_tab / volume_tab。書的內容以檔案為準，這裡只建索引。

CLI：python -m novellib.shelf register <source> <source_book_id> <folder_name> [title]
     書檔要先放在 shelf/<source>/<folder_name>/ 底下；可重複執行，只有新增或內容變了的檔才會讓版本號前進。
"""

import datetime as dt
import hashlib
import re
import sys
import zipfile

from novellib.config import COVERS_DIR, SHELF_DIR

SHELF_VERSION_KEY = "shelf.version"
DEFAULT_LIBRARY_CODE = "default"
# 書架主人的閱讀記錄：裝置與主人自己的線上閱讀共用這一份
DEFAULT_READING_CODE = "default"
CHAPTER_RANGE_PATTERN = re.compile(r"^(\d{4})_(\d{4})\.epub$")
COVER_SUFFIXES = (".jpg", ".jpeg", ".png")


def read_epub_cover(path):
    """回傳 (副檔名, 圖檔內容)；書檔裡沒有標成封面的圖時回傳 ("", b"")。"""
    with zipfile.ZipFile(path) as archive:
        container = archive.read("META-INF/container.xml").decode("utf-8")
        opf_path = re.search(r'full-path="([^"]+)"', container).group(1)
        opf = archive.read(opf_path).decode("utf-8")
        item = re.search(r'<item\b[^>]*\bid="cover-image"[^>]*>', opf) or re.search(r'<item\b[^>]*properties="cover-image"[^>]*>', opf)
        if not item:
            return "", b""
        href = re.search(r'href="([^"]+)"', item.group(0)).group(1)
        suffix = "." + href.rsplit(".", 1)[-1].lower()
        if suffix not in COVER_SUFFIXES:
            return "", b""
        base = opf_path.rsplit("/", 1)[0] + "/" if "/" in opf_path else ""
        return suffix, archive.read(base + href)


def read_epub_title_author_and_chapter_count(path):
    """回傳 (書名, 作者, spine 裡 id 以 chapter 開頭的項目數)。"""
    with zipfile.ZipFile(path) as archive:
        container = archive.read("META-INF/container.xml").decode("utf-8")
        opf = archive.read(re.search(r'full-path="([^"]+)"', container).group(1)).decode("utf-8")
    title = re.search(r"<dc:title[^>]*>(.*?)</dc:title>", opf, re.S)
    author = re.search(r"<dc:creator[^>]*>(.*?)</dc:creator>", opf, re.S)
    chapter_count = len([item for item in re.findall(r'<itemref idref="([^"]+)"', opf) if item.startswith("chapter")])
    return (title.group(1).strip() if title else path.stem, author.group(1).strip() if author else "", chapter_count)


def read_shelf_version():
    from novellib.model import SettingTab

    row = SettingTab.objects.filter(key=SHELF_VERSION_KEY).first()
    return int(row.value) if row else 0


def register_book_and_index_volumes_and_store_cover_and_bump_versions(source, source_book_id, folder_name, title, now):
    """建立或取得這本書，把它資料夾裡的每個 .epub 登記成 volume，並把書放進預設書庫。
    這本書還沒有封面時，從第一個書檔取出封面圖存到封面資料夾。
    有檔案新增或內容變動時：這本書的 version 加一、last_changed_at 設為 now，書架的版本號加一。
    回傳 (書, 新增或變動的檔案路徑清單)。"""
    from django.db import transaction

    from novellib.model import BookTab, LibraryBookTab, SettingTab, VolumeTab

    folder = SHELF_DIR / source / folder_name
    files = sorted(folder.glob("*.epub"))
    if not files:
        raise ValueError(f"沒有書檔：{folder}")
    with transaction.atomic():
        book, _created = BookTab.objects.get_or_create(
            source=source, source_book_id=source_book_id, defaults={"folder_name": folder_name, "title": title or folder_name}
        )
        if book.folder_name != folder_name:
            raise ValueError(f"這本書已登記在資料夾 {book.folder_name}，路徑發布後不改")
        changed_paths = []
        chapter_total = 0
        for order, path in enumerate(files):
            relative = f"{source}/{folder_name}/{path.name}"
            content_version = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
            volume_title, author, chapter_count = read_epub_title_author_and_chapter_count(path)
            chapter_range = CHAPTER_RANGE_PATTERN.match(path.name)
            if chapter_range:
                first_chapter = int(chapter_range.group(1))
                last_chapter = first_chapter + chapter_count - 1
                sealed = last_chapter == int(chapter_range.group(2))
                chapter_total += chapter_count
            else:
                first_chapter, last_chapter, sealed = None, None, True
            existing = VolumeTab.objects.filter(path=relative).first()
            if not existing or existing.content_version != content_version:
                changed_paths.append(relative)
            VolumeTab.objects.update_or_create(
                path=relative,
                defaults={
                    "book": book,
                    "title": volume_title,
                    "size_bytes": path.stat().st_size,
                    "content_version": content_version,
                    "first_chapter": first_chapter,
                    "last_chapter": last_chapter,
                    "sealed": sealed,
                    "display_order": order,
                },
            )
            if author and not book.author:
                book.author = author
        book.fetched_count = chapter_total or len(files)
        if not book.cover_path:
            suffix, cover = read_epub_cover(files[0])
            if cover:
                book.cover_path = f"{source}/{folder_name}{suffix}"
                (COVERS_DIR / source).mkdir(parents=True, exist_ok=True)
                (COVERS_DIR / book.cover_path).write_bytes(cover)
        if changed_paths:
            book.version += 1
            book.last_changed_at = now
            SettingTab.objects.update_or_create(key=SHELF_VERSION_KEY, defaults={"value": str(read_shelf_version() + 1)})
        book.save()
        LibraryBookTab.objects.get_or_create(library_code=DEFAULT_LIBRARY_CODE, book=book)
    return book, changed_paths


def main(argv):
    if len(argv) not in (4, 5) or argv[0] != "register":
        raise SystemExit("用法：python -m novellib.shelf register <source> <source_book_id> <folder_name> [title]")
    from novellib.db import create_tables_from_sql, setup_django

    setup_django()
    create_tables_from_sql()
    book, changed_paths = register_book_and_index_volumes_and_store_cover_and_bump_versions(
        argv[1], argv[2], argv[3], argv[4] if len(argv) == 5 else "", dt.datetime.now().replace(microsecond=0)
    )
    print(f"book {book.id} {book.source}/{book.folder_name}: version {book.version}, {book.volumes.count()} 個書檔，"
          f"新增或變動 {len(changed_paths)} 個，書架版本 {read_shelf_version()}")


if __name__ == "__main__":
    main(sys.argv[1:])
