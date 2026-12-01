"""把書架上的 EPUB 拆給線上閱讀用：一個書檔的 spine 順序與章名、一個 spine 項目的內文、書檔裡的圖。

spine 的編號就是 OPF 裡 <spine> 的順序（從 0 起算），和閱讀器裝置回報閱讀位置用的編號相同。
內文留下的字和閱讀器裝置數「第幾個字」時算進去的字相同（見 DROPPED_WITH_CONTENT）。
內文只留排版需要的標籤，其它標籤拿掉、文字留著；圖的來源改寫成呼叫端給的網址前綴加上圖在書檔裡的路徑。
"""

import functools
import html
import mimetypes
import posixpath
import re
import urllib.parse
import zipfile
from html.parser import HTMLParser
from xml.etree import ElementTree

OPF_NAMESPACE = "{http://www.idpf.org/2007/opf}"
ALLOWED_TAGS = frozenset("""p br hr h1 h2 h3 h4 h5 h6 div span em strong b i u s sup sub ruby rt rb blockquote
ul ol li table thead tbody tr td th figure figcaption pre code img""".split())
VOID_TAGS = frozenset(("br", "hr", "img"))
# 只送點陣圖；SVG 可以夾帶程式，不送
SERVED_IMAGE_TYPES = frozenset(("image/jpeg", "image/png", "image/gif", "image/webp"))
# 這些標籤連同裡面的文字一起丟掉。這份名單決定內文剩下哪些字，也就決定「第幾個字」怎麼數；
# 它和閱讀器裝置數字的規則相同，兩邊的文字位置才對得上，不可以單獨改
DROPPED_WITH_CONTENT = frozenset(("script", "style", "head", "title", "rp"))


def opf_path_of(archive):
    container = archive.read("META-INF/container.xml").decode("utf-8")
    return re.search(r'full-path="([^"]+)"', container).group(1)


@functools.lru_cache(maxsize=512)
def spine_of_volume(epub_path, content_version):
    """回傳 ((書檔內的路徑, 章名), ...)，依 spine 順序；目錄裡沒有列的項目（封面、書名頁）章名是空字串。
    content_version 只用來在書檔內容變了之後重讀。"""
    with zipfile.ZipFile(epub_path) as archive:
        opf_path = opf_path_of(archive)
        base = posixpath.dirname(opf_path)
        package = ElementTree.fromstring(archive.read(opf_path))
        href_of_id = {item.get("id"): item.get("href") for item in package.iter(f"{OPF_NAMESPACE}item")}
        nav_href = next((item.get("href") for item in package.iter(f"{OPF_NAMESPACE}item") if "nav" in (item.get("properties") or "").split()), None)
        labels = {}
        if nav_href:
            nav_text = archive.read(posixpath.join(base, nav_href)).decode("utf-8")
            for href, label in re.findall(r'<a href="([^"#]+)[^"]*">(.*?)</a>', nav_text, re.S):
                labels.setdefault(urllib.parse.unquote(href), html.unescape(re.sub(r"<[^>]+>", "", label)).strip())
        spine = []
        for itemref in package.iter(f"{OPF_NAMESPACE}itemref"):
            href = urllib.parse.unquote(href_of_id[itemref.get("idref")])
            spine.append((posixpath.join(base, href), labels.get(href, "")))
        return tuple(spine)


class BodySanitizer(HTMLParser):
    """把一頁 XHTML 的 <body> 內容轉成只含 ALLOWED_TAGS 的 HTML。"""

    def __init__(self, page_dir, image_prefix):
        super().__init__(convert_charrefs=True)
        self.page_dir = page_dir
        self.image_prefix = image_prefix
        self.pieces = []
        # 內文的每一段文字，依出現順序；一段是兩個標籤之間連續的文字
        self.text_runs = []
        self.in_body = False
        self.dropped_depth = 0

    def image_source(self, source):
        if not source or re.match(r"^[a-z][a-z0-9+.\-]*:", source, re.I):
            return ""
        path = posixpath.normpath(posixpath.join(self.page_dir, urllib.parse.unquote(source.split("#")[0])))
        return self.image_prefix + urllib.parse.quote(path)

    def handle_starttag(self, tag, attrs):
        if tag == "body":
            self.in_body = True
            return
        if not self.in_body:
            return
        if tag in DROPPED_WITH_CONTENT:
            self.dropped_depth += 1
            return
        if self.dropped_depth:
            return
        attributes = dict(attrs)
        if tag in ("img", "image"):
            source = self.image_source(attributes.get("src") or attributes.get("xlink:href") or attributes.get("href"))
            if source:
                self.pieces.append(f'<img src="{html.escape(source)}" alt="{html.escape(attributes.get("alt") or "")}">')
            return
        if tag in ALLOWED_TAGS:
            self.pieces.append(f"<{tag}>")

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and tag not in ("image",):
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag == "body":
            self.in_body = False
            return
        if not self.in_body:
            return
        if tag in DROPPED_WITH_CONTENT:
            self.dropped_depth = max(0, self.dropped_depth - 1)
            return
        if not self.dropped_depth and tag in ALLOWED_TAGS and tag not in VOID_TAGS:
            self.pieces.append(f"</{tag}>")

    def handle_data(self, data):
        if self.in_body and not self.dropped_depth:
            self.pieces.append(html.escape(data, quote=False))
            self.text_runs.append(data)


def spine_item_html(epub_path, content_version, spine_index, image_prefix):
    """回傳這個 spine 項目的內文（只含排版標籤的 HTML）。沒有這個編號時丟 LookupError。"""
    spine = spine_of_volume(epub_path, content_version)
    if not 0 <= spine_index < len(spine):
        raise LookupError("no such spine item")
    page_path = spine[spine_index][0]
    with zipfile.ZipFile(epub_path) as archive:
        text = archive.read(page_path).decode("utf-8")
    sanitizer = BodySanitizer(posixpath.dirname(page_path), image_prefix)
    sanitizer.feed(text)
    sanitizer.close()
    return "".join(sanitizer.pieces)


@functools.lru_cache(maxsize=48)
def text_runs_of_volume(epub_path, content_version):
    """回傳這個書檔每個 spine 項目的文字：((一段文字, ...), ...)，外層依 spine 順序。
    一段是內文裡兩個標籤之間連續的文字，和 spine_item_html 產生的 HTML 裡的文字節點一一對應。"""
    spine = spine_of_volume(epub_path, content_version)
    runs_of_items = []
    with zipfile.ZipFile(epub_path) as archive:
        for page_path, _title in spine:
            sanitizer = BodySanitizer(posixpath.dirname(page_path), "")
            sanitizer.feed(archive.read(page_path).decode("utf-8"))
            sanitizer.close()
            runs_of_items.append(tuple(sanitizer.text_runs))
    return tuple(runs_of_items)


def image_in_volume(epub_path, name):
    """回傳 (圖的內容, 媒體類型)。書檔裡沒有這個檔，或它不是圖時丟 LookupError。"""
    content_type = mimetypes.guess_type(name)[0] or ""
    if content_type not in SERVED_IMAGE_TYPES:
        raise LookupError("not an image")
    with zipfile.ZipFile(epub_path) as archive:
        try:
            return archive.read(name), content_type
        except KeyError:
            raise LookupError("no such file in the volume") from None
