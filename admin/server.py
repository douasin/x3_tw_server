"""書架管理頁：管理頁的路徑下提供靜態頁、路徑式 JSON API 與寫入操作。

用法：python run.py（或 python -m admin.server）
路徑、PIN、埠讀自 .env（DASH_PATH / DASH_PIN / DASH_PORT），都有預設值，見 novellib/config.py。
DASH_PIN 是空的時候寫入不驗 PIN；有設的時候每個寫入都要帶對的 PIN。

路由（管理頁的路徑之後，全部尾斜線）：
  GET  /                                 靜態首頁
  GET  static/<name>
  GET  api/state/                        系統、各表筆數
  GET  api/books/                        書架上的書與閱讀位置
  GET  cover/<book_id>/                  一本書的封面圖
  GET  api/imports/                      收下來還沒確認的匯入檔
  POST api/imports/upload/?name=         body 為 .epub 或 .txt 檔，PIN 放 X-Pin 標頭；收下並回它的書名、作者、章
  POST api/imports/<id>/confirm/         {pin, title, author, bookId}  放進書架；bookId 是 null 時成為新書，否則成為那本書的一冊
  POST api/imports/<id>/cancel/          {pin}        丟掉這個收下來的檔
  POST api/books/<book_id>/delete/       {pin}        刪掉這本書與它的檔案
  GET  api/wallpapers/                   桌布清單
  GET  wallpaper/<id>/preview/           一張桌布轉檔後的預覽圖
  POST api/wallpapers/upload/?name=&fit=&dither=   body 為圖檔，PIN 放 X-Pin 標頭
  POST api/wallpapers/<id>/convert/      {pin, fitMode, dithered}  改轉檔方式並重新轉檔
  POST api/wallpapers/<id>/delete/       {pin}
  POST api/wallpapers/layout/            {pin, mode, sources, fixed, slots}  存桌布的配置（novellib.wallpaper_layout）
  POST api/wallpapers/<id>/placement/    {pin, placement}  把一張桌布歸到一般（0）或第幾個時段
  POST api/invoice_carrier/              {pin, code}  存發票的手機條碼，code 空字串是清掉
  GET  api/users/                        線上閱讀的用戶清單
  POST api/users/add/                    {pin, name}  建立用戶
  POST api/users/<id>/enable/  api/users/<id>/disable/   {pin}  啟用、停用這位用戶的連結
  POST api/users/<id>/relink/            {pin}        換一段新的連結，舊的失效
  POST api/users/<id>/book/              {pin, bookId, visible}  這位用戶看不看得到這本書
  POST api/users/<id>/limit/             {pin, settings}  這位用戶的閱讀時間限制設定，各項見 novellib/reading_limit.py
  reader/…                               書架主人自己的線上閱讀，路由見下面「讀者介面」

讀者介面有兩個入口，底下的路由相同：主人在 <DASH_PATH>/reader/，用戶在 /u/<用戶的連結代碼>/：
  GET  /                                 書架頁；帶 ?book=<book_id> 時是那本書的閱讀頁
  GET  api/shelf/                        這位讀者看得到的書，依他的最近閱讀排序
  GET  cover/<book_id>/                  一本書的封面圖
  GET  api/book/<book_id>/               一本書的各冊、各冊的章、這位讀者最後讀到的位置
  GET  api/chapter/<volume_id>/<spine>/  一個 spine 項目的內文
  GET  image/<volume_id>/<書檔內的路徑>   書檔裡的一張圖
  POST api/progress/                     {volumeId, spine, fraction, textOffset}  記下讀到哪：fraction 是章內的比例，
                                         textOffset 是那一頁第一個字是第幾個字（可以不給）
  GET  api/bookmarks/<book_id>/          這位讀者在這本書的書籤
  POST api/bookmark/                     {volumeId, spine, fraction, excerpt}  加一個書籤
  POST api/bookmark/<id>/delete/         刪掉自己的一個書籤
  GET  api/search/<book_id>/?q=          在這本書的內文裡找字
  GET  api/limit/                        這位讀者現在的閱讀時間限制狀況
  POST api/limit/extend/                 被鎖住時用掉今天的一次延長
  被閱讀時間限制鎖住時，api/chapter/ 回 403，內容帶 limit（同 api/limit/ 的回傳）

裝置介面在另一條秘密路徑 DEVICE_PATH 之下（空白則整體停用），每個請求都要帶 X-Device 標頭；回應格式見 admin/device_views.py：
  GET  status/                           書架版本、最後更新時間、書的數量、桌布版本、手機條碼
  GET  latest/                           最近更新的書（?limit=）
  GET  books/                            書庫裡的書，可分頁（?after=&limit=）
  GET  book/<id>/                        一本書的書檔與閱讀位置
  GET  file/<path>                       書檔，支援 Range
  POST progress/                         回報閱讀位置，body 每行 <spine> <頁> <總頁> <文字位置或 -> <路徑>
  GET  positions/                        這份閱讀記錄裡不是這台裝置回報的位置
  GET  reading_log/<代號>/               裝置的這個閱讀記錄檔已經收到第幾個位元組
  POST reading_log/<代號>/<起點>/<終點>/  交那個檔從起點到終點的每一段閱讀；起點不是收到的地方時回 409 與收到的地方
  GET  reading_time/                     這份閱讀記錄的閱讀時間摘要
  GET  font_supplements/?families=A,B    裝置有的這幾套閱讀字型的補充檔清單（novellib.font_supplement）
  GET  font_supplement/<字型>/<檔名>     一個字型補充檔，支援 Range
  GET  wallpapers/                       桌布清單，後面接桌布的配置
  POST wallpaper_layout/                 裝置交來它的桌布配置（novellib.wallpaper_layout 的那幾行），整份存成現在的配置
  GET  wallpaper/<檔名>                  一張桌布（裝置的格式），支援 Range
"""

import datetime as dt
import hmac
import json
import mimetypes
import re
import sys
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from novellib.config import DASH_PATH, DASH_PIN, DASH_PORT, DEVICE_PATH  # noqa: E402
from novellib.db import create_tables_from_sql, setup_django  # noqa: E402

setup_django()
create_tables_from_sql()

from django.core.exceptions import ObjectDoesNotExist  # noqa: E402
from django.db import close_old_connections  # noqa: E402

from admin import device_views, reader_views, views  # noqa: E402
from novellib import book_import, reading_limit  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_BODY_BYTES = 4096
MAX_PROGRESS_BODY_BYTES = 65536
FILE_CHUNK_BYTES = 65536
DEVICE_CODE_PATTERN = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")

ROUTES = [
    ("GET", re.compile(r"^$"), "index"),
    ("GET", re.compile(r"^index\.html$"), "index"),
    ("GET", re.compile(r"^static/(?P<name>[A-Za-z0-9_.\-]+(?:/[A-Za-z0-9_.\-]+)*)$"), "static"),
    ("GET", re.compile(r"^api/state/$"), "state"),
    ("GET", re.compile(r"^api/books/$"), "books"),
    ("GET", re.compile(r"^cover/(?P<book_id>\d+)/$"), "cover"),
    ("GET", re.compile(r"^api/imports/$"), "staged_imports"),
    ("POST", re.compile(r"^api/imports/upload/$"), "upload_import"),
    ("POST", re.compile(r"^api/imports/(?P<staging_id>[0-9a-f]{16})/confirm/$"), "confirm_import"),
    ("POST", re.compile(r"^api/imports/(?P<staging_id>[0-9a-f]{16})/cancel/$"), "cancel_import"),
    ("POST", re.compile(r"^api/books/(?P<book_id>\d+)/delete/$"), "delete_book"),
    ("GET", re.compile(r"^api/wallpapers/$"), "wallpapers"),
    ("GET", re.compile(r"^wallpaper/(?P<wallpaper_id>\d+)/preview/$"), "wallpaper_preview"),
    ("POST", re.compile(r"^api/wallpapers/upload/$"), "upload_wallpaper"),
    ("POST", re.compile(r"^api/wallpapers/order/$"), "order_wallpapers"),
    ("POST", re.compile(r"^api/wallpapers/layout/$"), "set_wallpaper_layout"),
    ("POST", re.compile(r"^api/wallpapers/(?P<wallpaper_id>\d+)/placement/$"), "set_wallpaper_placement"),
    ("POST", re.compile(r"^api/wallpapers/(?P<wallpaper_id>\d+)/convert/$"), "convert_wallpaper"),
    ("POST", re.compile(r"^api/wallpapers/(?P<wallpaper_id>\d+)/delete/$"), "delete_wallpaper"),
    ("POST", re.compile(r"^api/invoice_carrier/$"), "invoice_carrier"),
    ("GET", re.compile(r"^api/users/$"), "users"),
    ("GET", re.compile(r"^api/users/(?P<user_id>\d+)/reading_time/$"), "user_reading_time"),
    ("POST", re.compile(r"^api/users/add/$"), "add_user"),
    ("POST", re.compile(r"^api/users/(?P<user_id>\d+)/enable/$"), "enable_user"),
    ("POST", re.compile(r"^api/users/(?P<user_id>\d+)/disable/$"), "disable_user"),
    ("POST", re.compile(r"^api/users/(?P<user_id>\d+)/relink/$"), "relink_user"),
    ("POST", re.compile(r"^api/users/(?P<user_id>\d+)/book/$"), "user_book"),
    ("POST", re.compile(r"^api/users/(?P<user_id>\d+)/limit/$"), "user_limit"),
]
OWNER_READER_PREFIX = "reader/"
USER_PATH_PATTERN = re.compile(r"^/u/(?P<link_code>[0-9a-f]{32})(?P<rest>/.*)?$")
READER_ROUTES = [
    ("GET", re.compile(r"^$"), "reader_shelf_page"),
    ("GET", re.compile(r"^api/shelf/$"), "reader_shelf"),
    ("GET", re.compile(r"^cover/(?P<book_id>\d+)/$"), "reader_cover"),
    ("GET", re.compile(r"^api/book/(?P<book_id>\d+)/$"), "reader_book"),
    ("GET", re.compile(r"^api/chapter/(?P<volume_id>\d+)/(?P<spine>\d+)/$"), "reader_chapter"),
    ("GET", re.compile(r"^image/(?P<volume_id>\d+)/(?P<name>.+)$"), "reader_image"),
    ("POST", re.compile(r"^api/progress/$"), "reader_progress"),
    ("GET", re.compile(r"^api/bookmarks/(?P<book_id>\d+)/$"), "reader_bookmarks"),
    ("POST", re.compile(r"^api/bookmark/$"), "reader_add_bookmark"),
    ("POST", re.compile(r"^api/bookmark/(?P<bookmark_id>\d+)/delete/$"), "reader_delete_bookmark"),
    ("GET", re.compile(r"^api/search/(?P<book_id>\d+)/$"), "reader_search"),
    ("GET", re.compile(r"^api/limit/$"), "reader_limit"),
    ("GET", re.compile(r"^api/reading_time/$"), "reader_reading_time"),
    ("POST", re.compile(r"^api/reading_time/$"), "reader_store_offline_reading_time"),
    ("POST", re.compile(r"^api/limit/extend/$"), "reader_extend"),
    ("GET", re.compile(r"^(?P<name>app\.webmanifest|app_icon_(?:180|192|512)\.png|sw\.js|reading_stats\.js)$"),
     "reader_app_file"),
]
# 加到手機主畫面與離線閱讀時瀏覽器要的檔案：讀者路徑下的名稱 → (static 裡的檔名, Content-Type)。
# service worker 管得到的範圍是它自己所在的那一層，所以要從讀者路徑給，不能從 static/ 給
READER_APP_FILES = {
    "sw.js": ("reader_sw.js", "text/javascript; charset=utf-8"),
    "reading_stats.js": ("reading_stats.js", "text/javascript; charset=utf-8"),
    "app.webmanifest": ("reader_app.webmanifest", "application/manifest+json; charset=utf-8"),
    "app_icon_180.png": ("app_icon_180.png", "image/png"),
    "app_icon_192.png": ("app_icon_192.png", "image/png"),
    "app_icon_512.png": ("app_icon_512.png", "image/png"),
}
MAX_WALLPAPER_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_IMPORT_UPLOAD_BYTES = 200 * 1024 * 1024

DEVICE_ROUTES = [
    ("GET", re.compile(r"^status/$"), "device_status"),
    ("GET", re.compile(r"^latest/$"), "device_latest"),
    ("GET", re.compile(r"^books/$"), "device_books"),
    ("GET", re.compile(r"^book/(?P<book_id>\d+)/$"), "device_book"),
    ("GET", re.compile(r"^file/(?P<path>.+)$"), "device_file"),
    ("POST", re.compile(r"^progress/$"), "device_progress"),
    ("GET", re.compile(r"^positions/$"), "device_positions"),
    ("GET", re.compile(r"^reading_log/(?P<log_id>[0-9a-f]{8})/$"), "device_reading_log_offset"),
    ("POST", re.compile(r"^reading_log/(?P<log_id>[0-9a-f]{8})/(?P<start_offset>\d+)/(?P<end_offset>\d+)/$"),
     "device_store_reading_log_batch"),
    ("GET", re.compile(r"^reading_time/$"), "device_reading_time"),
    ("GET", re.compile(r"^wallpapers/$"), "device_wallpapers"),
    ("POST", re.compile(r"^wallpaper_layout/$"), "device_store_wallpaper_layout"),
    ("GET", re.compile(r"^font_supplements/$"), "device_font_supplements"),
    ("GET", re.compile(r"^font_supplement/(?P<family>[A-Za-z0-9]+)/(?P<name>[A-Za-z0-9_.\-]+)$"), "device_font_supplement"),
    ("GET", re.compile(r"^wallpaper/(?P<name>[^/]+)$"), "device_wallpaper"),
]


def is_pin_correct(candidate):
    """沒有設 PIN 時不驗；有設時要一樣。"""
    return not DASH_PIN or hmac.compare_digest(candidate.encode(), DASH_PIN.encode())


class DashboardHandler(BaseHTTPRequestHandler):
    server_version = "library-server/1"

    def relative_path(self, secret_path):
        """回傳 secret_path 之後的相對路徑；不在它底下回 None。"""
        prefix = f"/{secret_path}"
        path = self.path.split("?", 1)[0]
        if path == prefix:
            return ""
        if not path.startswith(prefix + "/"):
            return None
        return path[len(prefix) + 1 :]

    def dispatch(self, method):
        device_relative = self.relative_path(DEVICE_PATH) if DEVICE_PATH else None
        if device_relative is not None:
            self.dispatch_device(method, urllib.parse.unquote(device_relative))
            return
        user_match = USER_PATH_PATTERN.match(self.path.split("?", 1)[0])
        if user_match:
            self.dispatch_user(method, user_match["link_code"], user_match["rest"])
            return
        relative = self.relative_path(DASH_PATH)
        if relative is None:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if relative.startswith(OWNER_READER_PREFIX):
            self.dispatch_reader(method, relative[len(OWNER_READER_PREFIX):], reader_views.owner)
            return
        if relative == "" and not self.path.split("?", 1)[0].endswith("/"):
            # 沒有結尾斜線時，頁面裡的相對路徑（static/style.css）會被瀏覽器解析到秘密路徑之外而 404，轉到有斜線的網址
            self.send_response(HTTPStatus.MOVED_PERMANENTLY)
            self.send_header("Location", f"/{DASH_PATH}/")
            self.end_headers()
            return
        for route_method, pattern, name in ROUTES:
            match = pattern.match(relative)
            if match and route_method == method:
                try:
                    getattr(self, f"handle_{name}")(**match.groupdict())
                finally:
                    close_old_connections()
                return
        self.send_error(HTTPStatus.NOT_FOUND)

    def dispatch_user(self, method, link_code, rest):
        if not rest:
            # 和首頁一樣：沒有結尾斜線時頁面裡的相對路徑會解析到這位用戶的路徑之外
            self.send_response(HTTPStatus.MOVED_PERMANENTLY)
            self.send_header("Location", f"/u/{link_code}/")
            self.end_headers()
            return
        self.dispatch_reader(method, rest[1:], lambda: reader_views.reader_of_link_code_and_mark_seen(
            link_code, device_views.now_without_microseconds()))

    def dispatch_reader(self, method, relative, identify):
        """讀者介面：identify() 回傳這個請求是哪一位讀者，認不出來時丟 LookupError。"""
        for route_method, pattern, name in READER_ROUTES:
            match = pattern.match(relative)
            if match and route_method == method:
                try:
                    getattr(self, f"handle_{name}")(identify(), **match.groupdict())
                except LookupError:
                    self.send_error(HTTPStatus.NOT_FOUND)
                except reading_limit.ReadingLocked as exc:
                    self.send_json(HTTPStatus.FORBIDDEN, {"error": "閱讀時間到了", "limit": exc.status})
                except (ValueError, TypeError) as exc:
                    self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                finally:
                    close_old_connections()
                return
        self.send_error(HTTPStatus.NOT_FOUND)

    def handle_reader_shelf_page(self, reader):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        self.send_static("reader.html" if "book" in query else "reader_shelf.html")

    def handle_reader_app_file(self, reader, name):
        static_name, content_type = READER_APP_FILES[name]
        body = (STATIC_DIR / static_name).read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex")
        self.end_headers()
        self.wfile.write(body)

    def handle_reader_book(self, reader, book_id):
        self.send_json(HTTPStatus.OK, reader_views.book_for_reading(reader, int(book_id), device_views.now_without_microseconds()))

    def handle_reader_chapter(self, reader, volume_id, spine):
        self.send_json(HTTPStatus.OK, reader_views.chapter(reader, int(volume_id), int(spine), device_views.now_without_microseconds()))

    def handle_reader_limit(self, reader):
        self.send_json(HTTPStatus.OK, reader_views.limit_status_of_reader(reader, device_views.now_without_microseconds()))

    def handle_reader_reading_time(self, reader):
        self.send_json(HTTPStatus.OK, reader_views.reading_time_summary_of_reader(reader, device_views.now_without_microseconds()))

    def handle_reader_store_offline_reading_time(self, reader):
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_PROGRESS_BODY_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        try:
            stretches = json.loads(self.rfile.read(length) or b"{}")["stretches"]
        except (KeyError, TypeError) as exc:
            raise ValueError("stretches required") from exc
        self.send_json(HTTPStatus.OK, reader_views.store_offline_reading_stretches(
            reader, stretches, device_views.now_without_microseconds()))

    def handle_reader_extend(self, reader):
        self.send_json(HTTPStatus.OK, reader_views.use_one_extension(reader, device_views.now_without_microseconds()))

    def handle_reader_image(self, reader, volume_id, name):
        body, content_type = reader_views.image(reader, int(volume_id), urllib.parse.unquote(name))
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "private, max-age=86400")
        self.send_header("X-Robots-Tag", "noindex")
        self.end_headers()
        self.wfile.write(body)

    def read_reader_body(self):
        """讀讀者介面的 JSON body；太大時已回應，回傳 None。"""
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_BODY_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return None
        return json.loads(self.rfile.read(length) or b"{}")

    def handle_reader_bookmarks(self, reader, book_id):
        self.send_json(HTTPStatus.OK, reader_views.bookmarks(reader, int(book_id)))

    def handle_reader_add_bookmark(self, reader):
        payload = self.read_reader_body()
        if payload is None:
            return
        self.send_json(HTTPStatus.OK, reader_views.add_bookmark(
            reader, int(payload.get("volumeId")), int(payload.get("spine")), float(payload.get("fraction")),
            str(payload.get("excerpt", ""))))

    def handle_reader_delete_bookmark(self, reader, bookmark_id):
        self.send_json(HTTPStatus.OK, reader_views.delete_bookmark(reader, int(bookmark_id)))

    def handle_reader_search(self, reader, book_id):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        self.send_json(HTTPStatus.OK, reader_views.search(reader, int(book_id), query.get("q", [""])[0]))

    def handle_reader_progress(self, reader):
        payload = self.read_reader_body()
        if payload is None:
            return
        self.send_json(HTTPStatus.OK, reader_views.store_position_and_count_reading_time_and_update_limit_and_recompute_owner_schedule(
            reader, int(payload.get("volumeId")), int(payload.get("spine")), float(payload.get("fraction")),
            None if payload.get("textOffset") is None else int(payload.get("textOffset")),
            device_views.now_without_microseconds()))

    def handle_reader_shelf(self, reader):
        self.send_json(HTTPStatus.OK, reader_views.shelf(reader, device_views.now_without_microseconds()))

    def handle_reader_cover(self, reader, book_id):
        self.send_image_file(lambda: reader_views.cover_file_path(reader, int(book_id)))

    def dispatch_device(self, method, relative):
        device_code = self.headers.get("X-Device", "")
        if not DEVICE_CODE_PATTERN.match(device_code):
            self.send_text(HTTPStatus.BAD_REQUEST, ["X-Device header required"])
            return
        for route_method, pattern, name in DEVICE_ROUTES:
            match = pattern.match(relative)
            if match and route_method == method:
                try:
                    now = device_views.now_without_microseconds()
                    device = device_views.get_or_register_device_and_mark_seen(device_code, now)
                    getattr(self, f"handle_{name}")(device, now, **match.groupdict())
                except LookupError:
                    self.send_error(HTTPStatus.NOT_FOUND)
                except ValueError as exc:
                    self.send_text(HTTPStatus.BAD_REQUEST, [str(exc)])
                finally:
                    close_old_connections()
                return
        self.send_error(HTTPStatus.NOT_FOUND)

    def query_number(self, name, default, maximum):
        """讀網址參數裡的非負整數；沒帶用 default，超過 maximum 以 maximum 計。"""
        values = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get(name)
        return min(int(values[0]), maximum) if values else default

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")

    # ---- GET

    def handle_index(self):
        self.send_static("index.html")

    def handle_static(self, name):
        self.send_static(name)

    def handle_state(self):
        self.send_json(HTTPStatus.OK, views.state(dt.datetime.now()))

    def handle_books(self):
        self.send_json(HTTPStatus.OK, views.books())

    def handle_wallpapers(self):
        self.send_json(HTTPStatus.OK, views.wallpapers())

    def handle_wallpaper_preview(self, wallpaper_id):
        self.send_image_file(lambda: views.wallpaper_preview_path(int(wallpaper_id)))

    def handle_cover(self, book_id):
        self.send_image_file(lambda: views.cover_file_path(int(book_id)))

    def send_image_file(self, locate):
        """送出 locate() 回傳的圖檔；查不到或檔案不在時回 404。"""
        try:
            target = locate()
            body = target.read_bytes()
        except (LookupError, OSError):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mimetypes.guess_type(target.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex")
        self.end_headers()
        self.wfile.write(body)

    # ---- 裝置介面

    def handle_device_status(self, device, now):
        self.send_text(HTTPStatus.OK, device_views.status_lines(device))

    def handle_device_latest(self, device, now):
        limit = self.query_number("limit", device_views.DEFAULT_LATEST_LIMIT, device_views.MAX_LIMIT)
        self.send_text(HTTPStatus.OK, device_views.latest_lines(device, limit))

    def handle_device_books(self, device, now):
        limit = self.query_number("limit", device_views.DEFAULT_BOOKS_LIMIT, device_views.MAX_LIMIT)
        after = self.query_number("after", 0, sys.maxsize)
        self.send_text(HTTPStatus.OK, device_views.books_lines(device, after, max(limit, 1)))

    def handle_device_book(self, device, now, book_id):
        after = self.query_number("after", None, sys.maxsize)
        limit = self.query_number("limit", device_views.DEFAULT_BOOK_FILES_LIMIT, device_views.MAX_LIMIT)
        self.send_text(HTTPStatus.OK, device_views.book_lines(device, int(book_id), after, max(limit, 1)))

    def handle_device_file(self, device, now, path):
        self.send_file_with_range(device_views.volume_file_path(device, path), "application/epub+zip")

    def handle_device_positions(self, device, now):
        self.send_text(HTTPStatus.OK, device_views.positions_lines(device))

    def handle_device_wallpapers(self, device, now):
        self.send_text(HTTPStatus.OK, device_views.wallpaper_lines())

    def handle_device_store_wallpaper_layout(self, device, now):
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_PROGRESS_BODY_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        version, changed_at = device_views.store_wallpaper_layout_lines(self.rfile.read(length).decode("utf-8"))
        self.send_text(HTTPStatus.OK, [f"OK {version} {changed_at}"])

    def handle_device_font_supplements(self, device, now):
        families = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("families", [""])[0]
        self.send_text(HTTPStatus.OK, device_views.font_supplement_lines([family for family in families.split(",") if family]))

    def handle_device_font_supplement(self, device, now, family, name):
        self.send_file_with_range(device_views.font_supplement_file_path(family, name), "application/octet-stream")

    def handle_device_wallpaper(self, device, now, name):
        self.send_file_with_range(device_views.wallpaper_file_path(name), "image/bmp")

    def handle_device_progress(self, device, now):
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_PROGRESS_BODY_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        stored = device_views.store_progress_lines_and_recompute_next_check_at(device, self.rfile.read(length).decode("utf-8"), now)
        self.send_text(HTTPStatus.OK, [f"OK {stored}"])

    def handle_device_reading_log_offset(self, device, now, log_id):
        self.send_text(HTTPStatus.OK, [f"O {device_views.reading_log_offset_of(device, log_id)}"])

    def handle_device_store_reading_log_batch(self, device, now, log_id, start_offset, end_offset):
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_PROGRESS_BODY_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        try:
            counted, seconds, not_counted = device_views.store_reading_log_batch(
                device, log_id, int(start_offset), int(end_offset), self.rfile.read(length).decode("utf-8"), now)
        except device_views.ReadingLogOutOfPlace as exc:
            # 這一批不是從收到的地方接下去的：告訴裝置伺服器收到哪，它從那裡重交
            self.send_text(HTTPStatus.CONFLICT, [f"O {exc.expected_offset}"])
            return
        self.send_text(HTTPStatus.OK, [f"OK {counted} {seconds} {not_counted}"])

    def handle_device_reading_time(self, device, now):
        self.send_text(HTTPStatus.OK, device_views.reading_time_lines(device, now))

    # ---- POST（有設 PIN 時皆需 PIN）

    def read_pin_protected_body(self):
        """讀 JSON body 並驗 PIN；失敗時已回應，回傳 None。"""
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_BODY_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return None
        payload = json.loads(self.rfile.read(length) or b"{}")
        if not is_pin_correct(str(payload.get("pin", ""))):
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "PIN 錯誤"})
            return None
        return payload

    def handle_staged_imports(self):
        self.send_json(HTTPStatus.OK, views.staged_imports())

    def handle_upload_import(self):
        """body 是 .epub 或 .txt 檔本身；PIN 放在 X-Pin 標頭，原檔名放在網址參數 name。邊收邊寫進暫存資料夾。"""
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_IMPORT_UPLOAD_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        if not is_pin_correct(self.headers.get("X-Pin", "")):
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "PIN 錯誤"})
            return
        file_name = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("name", [""])[0]
        try:
            staged_path = book_import.new_staged_path_for(file_name)
            remaining = length
            with open(staged_path, "wb") as target:
                while remaining > 0:
                    chunk = self.rfile.read(min(FILE_CHUNK_BYTES, remaining))
                    if not chunk:
                        break
                    target.write(chunk)
                    remaining -= len(chunk)
            result = views.stage_import_file(file_name, staged_path)
        except ValueError as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        self.send_json(HTTPStatus.OK, result)

    def handle_confirm_import(self, staging_id):
        self.mutate(lambda payload: views.confirm_import(
            staging_id, str(payload.get("title", "")), str(payload.get("author", "")),
            None if payload.get("bookId") is None else int(payload.get("bookId"))))

    def handle_cancel_import(self, staging_id):
        self.mutate(lambda payload: views.cancel_import(staging_id))

    def handle_delete_book(self, book_id):
        self.mutate(lambda payload: views.delete_book(int(book_id)))

    def handle_convert_wallpaper(self, wallpaper_id):
        self.mutate(lambda payload: views.set_wallpaper_conversion(
            int(wallpaper_id), str(payload.get("fitMode", "")), bool(payload.get("dithered"))))

    def handle_order_wallpapers(self):
        self.mutate(lambda payload: views.set_wallpaper_order([int(value) for value in payload.get("ids", [])]))

    def handle_set_wallpaper_layout(self):
        self.mutate(lambda payload: views.set_wallpaper_layout(
            payload.get("mode", -1), payload.get("sources", []), payload.get("fixed", ""), payload.get("slots", []),
            payload.get("transparentTones", -1)))

    def handle_set_wallpaper_placement(self, wallpaper_id):
        self.mutate(lambda payload: views.set_wallpaper_placement(int(wallpaper_id), int(payload.get("placement", -1))))

    def handle_delete_wallpaper(self, wallpaper_id):
        self.mutate(lambda payload: views.delete_wallpaper(int(wallpaper_id)))

    def handle_invoice_carrier(self):
        self.mutate(lambda payload: views.set_invoice_carrier(str(payload.get("code", ""))))

    def handle_users(self):
        self.send_json(HTTPStatus.OK, reader_views.users())

    def handle_user_reading_time(self, user_id):
        try:
            self.send_json(HTTPStatus.OK, reader_views.reading_time_summary_of_user(
                int(user_id), device_views.now_without_microseconds()))
        except LookupError:
            self.send_error(HTTPStatus.NOT_FOUND)

    def handle_add_user(self):
        self.mutate(lambda payload: reader_views.create_user(str(payload.get("name", ""))))

    def handle_enable_user(self, user_id):
        self.mutate(lambda payload: reader_views.set_user_enabled(int(user_id), True))

    def handle_disable_user(self, user_id):
        self.mutate(lambda payload: reader_views.set_user_enabled(int(user_id), False))

    def handle_relink_user(self, user_id):
        self.mutate(lambda payload: reader_views.replace_user_link_code(int(user_id)))

    def handle_user_book(self, user_id):
        self.mutate(lambda payload: reader_views.set_user_book_visible(
            int(user_id), int(payload.get("bookId", 0)), bool(payload.get("visible"))))

    def handle_user_limit(self, user_id):
        self.mutate(lambda payload: reader_views.set_user_limit_settings(int(user_id), payload.get("settings") or {}))

    def handle_upload_wallpaper(self):
        """body 是圖檔本身；PIN 放在 X-Pin 標頭，原檔名、縮放方式、是否用誤差擴散放在網址參數 name / fit / dither。"""
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_WALLPAPER_UPLOAD_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return
        if not is_pin_correct(self.headers.get("X-Pin", "")):
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "PIN 錯誤"})
            return
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        try:
            result = views.add_wallpaper(query.get("name", [""])[0], self.rfile.read(length), query.get("fit", [""])[0],
                                         query.get("dither", ["1"])[0] == "1")
        except ValueError as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        self.send_json(HTTPStatus.OK, result)

    def mutate(self, action):
        """驗 PIN 後執行 action(payload) 並回傳它的結果；查無資料或參數不對回 400。"""
        payload = self.read_pin_protected_body()
        if payload is None:
            return
        try:
            result = action(payload)
        except ObjectDoesNotExist:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "沒有這筆資料"})
            return
        except (ValueError, LookupError) as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        self.send_json(HTTPStatus.OK, result)

    # ---- 回應

    def send_static(self, name):
        target = (STATIC_DIR / name).resolve()
        if STATIC_DIR not in target.parents or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        body = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex")
        self.end_headers()
        self.wfile.write(body)

    def send_text(self, status, lines):
        body = ("\n".join(lines) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file_with_range(self, target, content_type):
        """送出整個檔案；請求帶 Range: bytes=<起>-[<迄>] 時只送那一段（206）。"""
        size = target.stat().st_size
        start, end = 0, size - 1
        requested = re.match(r"^bytes=(\d+)-(\d*)$", self.headers.get("Range", ""))
        if requested:
            start = int(requested.group(1))
            end = min(int(requested.group(2)), size - 1) if requested.group(2) else size - 1
            if start > end:
                self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
        self.send_response(HTTPStatus.PARTIAL_CONTENT if requested else HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if requested:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        remaining = end - start + 1
        with open(target, "rb") as source:
            source.seek(start)
            while remaining > 0:
                chunk = source.read(min(FILE_CHUNK_BYTES, remaining))
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):  # noqa: A002 沿用父類簽名
        # 請求行裡有秘密路徑，寫進 log 前換成代稱
        line = format % args
        for name, secret_path in (("DASH_PATH", DASH_PATH), ("DEVICE_PATH", DEVICE_PATH)):
            if secret_path:
                line = line.replace(f"/{secret_path}", f"/<{name}>")
        sys.stderr.write(f"{dt.datetime.now():%H:%M:%S} {self.address_string()} {line}\n")


def exit_on_signal(signum, _frame):
    """收到結束的訊號就正常離開。"""
    raise SystemExit(0)


def main():
    import signal

    signal.signal(signal.SIGTERM, exit_on_signal)
    signal.signal(signal.SIGINT, exit_on_signal)
    if not DASH_PATH:
        raise SystemExit("DASH_PATH 是空的，拒絕啟動")
    if DEVICE_PATH == DASH_PATH:
        raise SystemExit("DEVICE_PATH 不可與 DASH_PATH 相同")
    server = ThreadingHTTPServer(("0.0.0.0", DASH_PORT), DashboardHandler)
    print(f"library server on port {DASH_PORT}  pin={'on' if DASH_PIN else 'off'}  "
          f"device={'on' if DEVICE_PATH else 'off'}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
