"""匯入書：收下一個 .epub 或 .txt 檔，說明它是什麼，確認之後放進書架；以及刪掉一本書。

收下來的檔先放在暫存資料夾（IMPORT_STAGING_DIR），一個檔兩個檔案：<代號><副檔名> 是檔案本身，
<代號>.json 是它的說明。確認之前不動書架；確認或取消之後兩個檔案都刪掉。

放進書架時書名就定下來了：書的資料夾名稱由書名產生，裝置上顯示的是資料夾名稱，之後不改。
"""

import json
import re
import secrets
import shutil
import threading
import zipfile

from novellib import font_supplement, txt_book
from novellib.config import COVERS_DIR, IMPORT_STAGING_DIR, SHELF_DIR
from novellib.shelf import (SHELF_VERSION_KEY, read_epub_title_author_and_chapter_count, read_shelf_version,
                            register_book_and_index_volumes_and_store_cover_and_bump_versions)
from novellib.sources import SOURCE_LOCAL, folder_name_from_title

KIND_OF_SUFFIX = {".epub": "epub", ".txt": "txt"}
STAGING_ID_PATTERN = re.compile(r"^[0-9a-f]{16}$")
# 說明裡列出前幾個章名，讓人看得出章切得對不對
FIRST_CHAPTER_TITLES_SHOWN = 8
# 放進書架時改成不壓縮存放的圖檔
IMAGE_SUFFIXES_STORED_UNCOMPRESSED = (".jpg", ".jpeg", ".png")


def suffix_of(file_name):
    return "." + file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""


def stem_of(file_name):
    return file_name.rsplit(".", 1)[0] if "." in file_name else file_name


def new_staged_path_for(file_name):
    """給一個要收下的檔案在暫存資料夾裡的新位置；不是 .epub 或 .txt 時丟 ValueError。"""
    suffix = suffix_of(file_name)
    if suffix not in KIND_OF_SUFFIX:
        raise ValueError("只收 .epub 與 .txt 檔")
    IMPORT_STAGING_DIR.mkdir(parents=True, exist_ok=True)
    return IMPORT_STAGING_DIR / (secrets.token_hex(8) + suffix)


def description_path_of(staging_id):
    return IMPORT_STAGING_DIR / f"{staging_id}.json"


def describe_staged_file_or_remove_it(file_name, staged_path):
    """讀剛收下的檔，把它的說明存在旁邊並回傳：書名、作者、幾章、前幾個章名。
    讀不出來時把這個檔刪掉並丟 ValueError。"""
    kind = KIND_OF_SUFFIX[staged_path.suffix]
    try:
        if kind == "epub":
            title, author, _chapter_count = read_epub_title_author_and_chapter_count(staged_path)
            chapter_titles = []
            chapter_count = None
        else:
            chapters = txt_book.split_into_chapters(txt_book.decode_text(staged_path.read_bytes()))
            if not chapters:
                raise ValueError("這個文字檔沒有內容")
            title, author = stem_of(file_name), ""
            chapter_titles = [chapter_title for chapter_title, _paragraphs in chapters[:FIRST_CHAPTER_TITLES_SHOWN]]
            chapter_count = len(chapters)
    except (zipfile.BadZipFile, KeyError, AttributeError, UnicodeDecodeError) as error:
        staged_path.unlink()
        raise ValueError("這個檔不是讀得懂的 EPUB") from error
    except ValueError:
        staged_path.unlink()
        raise
    description = {"id": staged_path.stem, "fileName": file_name, "kind": kind, "title": title, "author": author,
                   "chapterCount": chapter_count, "firstChapterTitles": chapter_titles,
                   "sizeBytes": staged_path.stat().st_size}
    description_path_of(staged_path.stem).write_text(json.dumps(description, ensure_ascii=False), encoding="utf-8")
    return description


def staged_files():
    """收下來還沒確認的每個檔的說明，照收下的先後。"""
    if not IMPORT_STAGING_DIR.is_dir():
        return []
    paths = sorted(IMPORT_STAGING_DIR.glob("*.json"), key=lambda path: path.stat().st_mtime)
    return [json.loads(path.read_text(encoding="utf-8")) for path in paths]


def description_of(staging_id):
    """這個代號的說明；沒有這個檔時丟 ValueError。"""
    if not STAGING_ID_PATTERN.match(staging_id) or not description_path_of(staging_id).exists():
        raise ValueError("沒有這個收下來的檔，可能已經確認或取消了")
    return json.loads(description_path_of(staging_id).read_text(encoding="utf-8"))


def remove_staged_file(staging_id):
    description = description_of(staging_id)
    (IMPORT_STAGING_DIR / (staging_id + suffix_of(description["fileName"]))).unlink(missing_ok=True)
    description_path_of(staging_id).unlink()


def is_compressed_image_entry(entry):
    return entry.compress_type != zipfile.ZIP_STORED and suffix_of(entry.filename) in IMAGE_SUFFIXES_STORED_UNCOMPRESSED


def write_epub_copy_with_images_stored_uncompressed(source_path, target):
    """把 source_path 這個 EPUB 寫成 target：項目、順序、內容都相同，只有圖改成不壓縮存放。
    寫完讀回來逐項比對；寫不出來或比對不符時丟 ValueError（target 可能留著寫到一半的檔）。"""
    with zipfile.ZipFile(source_path) as source:
        entries = source.infolist()
        with zipfile.ZipFile(target, "w") as copy:
            for entry in entries:
                copied = zipfile.ZipInfo(entry.filename, entry.date_time)
                copied.create_system = entry.create_system
                copied.external_attr = entry.external_attr
                compression = zipfile.ZIP_STORED if is_compressed_image_entry(entry) else entry.compress_type
                copy.writestr(copied, source.read(entry), compress_type=compression,
                              compresslevel=9 if compression == zipfile.ZIP_DEFLATED else None)
        with zipfile.ZipFile(target) as copy:
            if [entry.filename for entry in copy.infolist()] != [entry.filename for entry in entries]:
                raise ValueError("項目和原檔不同")
            if any(copy.read(copied) != source.read(entry) for copied, entry in zip(copy.infolist(), entries)):
                raise ValueError("內容和原檔不同")


def copy_epub_to_shelf_with_images_stored_uncompressed(source_path, target):
    """把收下的 EPUB 放到 target。裡面壓縮存放的圖改成不壓縮：閱讀器解開一個壓縮的項目要一整塊連續的記憶體，
    從封面做首頁縮圖時常常沒有，不壓縮的圖讀取時不需要。其它內容不變。
    沒有壓縮的圖、或這個檔的結構改寫不了（例如有加密的項目）時，照原樣複製。"""
    with zipfile.ZipFile(source_path) as source:
        images_to_store = [entry for entry in source.infolist() if is_compressed_image_entry(entry)]
    if images_to_store:
        try:
            write_epub_copy_with_images_stored_uncompressed(source_path, target)
            return
        except (zipfile.BadZipFile, zipfile.LargeZipFile, NotImplementedError, RuntimeError, OSError, ValueError):
            target.unlink(missing_ok=True)
    shutil.copyfile(source_path, target)


def write_volume_file(staged_path, kind, target, title, author):
    """把收下的檔做成書架上的一個書檔：EPUB 複製過去（圖改成不壓縮存放），文字檔切章後做成 EPUB。"""
    if kind == "epub":
        copy_epub_to_shelf_with_images_stored_uncompressed(staged_path, target)
        return
    chapters = txt_book.split_into_chapters(txt_book.decode_text(staged_path.read_bytes()))
    txt_book.build_epub(target, title, author, chapters)


def add_staged_file_to_shelf_and_remove_it(staging_id, title, author, book_id, now):
    """把一個收下來的檔放進書架並登記，然後把它從暫存資料夾刪掉。
    book_id 是 None：成為一本新書，title 是書名（不可空白，也不可和已有的書撞名）。
    book_id 是一本書：成為那本書的一冊，冊名是原檔名；title 與 author 不用。
    回傳那本書。不合規定時丟 ValueError，書架與暫存資料夾都不變。"""
    from novellib.model import BookTab

    description = description_of(staging_id)
    staged_path = IMPORT_STAGING_DIR / (staging_id + suffix_of(description["fileName"]))
    if book_id is None:
        folder_name = folder_name_from_title(title)
        if not folder_name:
            raise ValueError("書名不可以是空的")
        if BookTab.objects.filter(source=SOURCE_LOCAL, folder_name=folder_name).exists():
            raise ValueError(f"已經有一本書叫「{folder_name}」；換一個書名，或把檔案拖到那本書上加成一冊")
        source, source_book_id, book_title = SOURCE_LOCAL, secrets.token_hex(8), title
        volume_title, volume_author = title, author
    else:
        book = BookTab.objects.get(id=book_id)
        source, source_book_id, folder_name, book_title = book.source, book.source_book_id, book.folder_name, book.title
        volume_title, volume_author = stem_of(description["fileName"]), book.author
    folder = SHELF_DIR / source / folder_name
    target = folder / (folder_name_from_title(stem_of(description["fileName"])) + ".epub")
    if target.exists():
        raise ValueError(f"這本書已經有一個檔叫 {target.name}")
    folder.mkdir(parents=True, exist_ok=True)
    write_volume_file(staged_path, description["kind"], target, volume_title, volume_author)
    try:
        book, changed_paths = register_book_and_index_volumes_and_store_cover_and_bump_versions(
            source, source_book_id, folder_name, book_title, now)
    except Exception:
        target.unlink()
        if not any(folder.iterdir()):
            folder.rmdir()
        raise
    if book_id is None and author and book.author != author:
        book.author = author
        book.save(update_fields=["author", "updated_at"])
    remove_staged_file(staging_id)
    start_adding_missing_characters_to_font_supplements(changed_paths)
    return book


def start_adding_missing_characters_to_font_supplements(relative_paths):
    """有放字型的原始檔時，在背景把這幾個書檔裡缺的字加進字型補充檔；重新產生補充檔要幾十秒，不讓匯入等它。"""
    if not relative_paths or not font_supplement.FONT_SOURCES_DIR.is_dir():
        return
    threading.Thread(target=font_supplement.add_missing_characters_and_rebuild_supplements_or_log_failure,
                     args=(relative_paths,), daemon=True).start()


def delete_book_and_its_files_and_bump_shelf_version(book):
    """刪掉一本書：它的書檔與資料夾、封面、登記的資料、每份閱讀記錄在它上面的位置與書籤；書架的版本號加一，
    裝置下次同步時會把它的檔案刪掉。閱讀時間的統計留著。"""
    from django.db import transaction

    from novellib.model import BookmarkTab, ProgressTab, SettingTab

    volume_paths = [volume.path for volume in book.volumes.all()]
    folder = SHELF_DIR / book.source / book.folder_name
    cover = COVERS_DIR / book.cover_path if book.cover_path else None
    with transaction.atomic():
        ProgressTab.objects.filter(volume_path__in=volume_paths).delete()
        BookmarkTab.objects.filter(volume_path__in=volume_paths).delete()
        book.delete()
        SettingTab.objects.update_or_create(key=SHELF_VERSION_KEY, defaults={"value": str(read_shelf_version() + 1)})
    if folder.is_dir():
        shutil.rmtree(folder)
    if cover and cover.is_file():
        cover.unlink()
