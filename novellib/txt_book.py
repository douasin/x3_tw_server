"""把一個純文字檔做成 EPUB：判斷編碼、切章、產生書檔。

切章的規則：
- 一行去掉前後空白後不超過 HEADING_MAX_CHARACTERS 個字、開頭符合 HEADING_PATTERN、而且不是以句子的標點
  （SENTENCE_ENDINGS）結尾，就是一章的章名。
- 其它每個非空白的行是一段。
- 第一個章名之前的內容自成一章，章名是 OPENING_TITLE。
- 認出的章名不到 MIN_HEADINGS 個時，不照章名切，改成每 CHARACTERS_PER_PART 個字在段落的邊界切一份。
- 一章超過 MAX_CHARACTERS_PER_CHAPTER 個字時，在段落的邊界再切成幾份，章名後面加（1）（2）。
"""

import re
import uuid
import zipfile
from html import escape

HEADING_MAX_CHARACTERS = 40
MIN_HEADINGS = 2
CHARACTERS_PER_PART = 8000
MAX_CHARACTERS_PER_CHAPTER = 30000
OPENING_TITLE = "開頭"
PART_TITLE_FORMAT = "第 {number} 部分"

NUMBER = r"[0-9０-９零〇一二兩两三四五六七八九十百千萬万]+"
# 「第 N 章」這一類後面可以直接接章的標題；「序章」「後記」這一類的詞後面要是行尾、空白或標點才算，
# 不然「前言的一段」這種以同樣的字開頭的內文會被當成章名
AFTER_A_WORD = r"(?:$|[\s：:、，,\-—－｜|（(])"
HEADING_PATTERN = re.compile(
    rf"^(?:第\s*{NUMBER}\s*[章節节回卷部集篇話话]"
    rf"|卷\s*{NUMBER}{AFTER_A_WORD}"
    rf"|(?:序章|序幕|楔子|引子|前言|終章|终章|尾聲|尾声|後記|后记|番外){AFTER_A_WORD}"
    rf"|(?:Chapter|CHAPTER)\s+\d+{AFTER_A_WORD}|(?:Prologue|PROLOGUE|Epilogue|EPILOGUE){AFTER_A_WORD})"
)
# 以這些標點結尾的行是句子，不是章名
SENTENCE_ENDINGS = "。，；、"

# 依序試，第一個整份解得開的算數。同一份檔有時 Big5 與 GB18030 都解得開，這時當成 Big5
ENCODINGS = ("utf-8", "big5hkscs", "gb18030")

STYLESHEET = """body { margin: 0; padding: 0; }
h1 { font-size: 1.3em; margin: 1.5em 0 1em 0; text-align: center; }
p { margin: 0; text-indent: 2em; line-height: 1.6; }
.title-page { text-align: center; margin-top: 30%; }
.title-page p { text-indent: 0; }
"""


def decode_text(data):
    """把檔案內容解成文字；每一種編碼都解不開時丟 ValueError。"""
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", "replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    for encoding in ENCODINGS:
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError("認不出這個文字檔的編碼（試過 UTF-8、UTF-16、Big5、GB18030）")


def paragraphs_of(text):
    """每個非空白的行是一段，去掉前後的空白（含全形空白）。"""
    return [line.strip(" \t\r　") for line in text.splitlines() if line.strip(" \t\r　")]


def is_heading(paragraph):
    return (len(paragraph) <= HEADING_MAX_CHARACTERS and paragraph[-1] not in SENTENCE_ENDINGS
            and bool(HEADING_PATTERN.match(paragraph)))


def split_paragraphs_by_size(paragraphs, characters_per_piece):
    """把一串段落切成幾份，每份在段落的邊界結束、盡量不超過 characters_per_piece 個字；至少回一份。"""
    pieces = [[]]
    characters = 0
    for paragraph in paragraphs:
        if pieces[-1] and characters + len(paragraph) > characters_per_piece:
            pieces.append([])
            characters = 0
        pieces[-1].append(paragraph)
        characters += len(paragraph)
    return pieces


def split_into_chapters(text):
    """回傳 [(章名, [段落, …]), …]，沒有內容的章不留。"""
    paragraphs = paragraphs_of(text)
    if len([paragraph for paragraph in paragraphs if is_heading(paragraph)]) < MIN_HEADINGS:
        pieces = split_paragraphs_by_size(paragraphs, CHARACTERS_PER_PART)
        return [(PART_TITLE_FORMAT.format(number=number), piece) for number, piece in enumerate(pieces, start=1) if piece]

    chapters = [(OPENING_TITLE, [])]
    for paragraph in paragraphs:
        if is_heading(paragraph):
            chapters.append((paragraph, []))
        else:
            chapters[-1][1].append(paragraph)

    result = []
    for title, chapter_paragraphs in chapters:
        if not chapter_paragraphs:
            continue
        if sum(len(paragraph) for paragraph in chapter_paragraphs) <= MAX_CHARACTERS_PER_CHAPTER:
            result.append((title, chapter_paragraphs))
            continue
        for number, piece in enumerate(split_paragraphs_by_size(chapter_paragraphs, MAX_CHARACTERS_PER_CHAPTER), start=1):
            result.append((f"{title}（{number}）", piece))
    return result


def page(title, body, language):
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
        f'xml:lang="{language}" lang="{language}">\n<head>\n<meta charset="UTF-8"/>\n'
        f'<title>{escape(title)}</title>\n<link rel="stylesheet" type="text/css" href="style.css"/>\n</head>\n'
        f'<body>\n{body}\n</body>\n</html>\n'
    )


def build_epub(output_path, title, author, chapters, language="zh-TW"):
    """把 chapters（split_into_chapters 的回傳）寫成一個 EPUB：書名頁、每章一個檔、目錄。"""
    book_id = uuid.uuid4()
    manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>',
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>',
                '<item id="style" href="style.css" media-type="text/css"/>',
                '<item id="title" href="title.xhtml" media-type="application/xhtml+xml"/>']
    spine = ['<itemref idref="title"/>']
    files = {"style.css": STYLESHEET,
             "title.xhtml": page(title, f'<div class="title-page"><h1>{escape(title)}</h1><p>{escape(author)}</p></div>', language)}

    navigation = []
    for number, (chapter_title, paragraphs) in enumerate(chapters, start=1):
        name = f"chapter{number:04d}.xhtml"
        body = f"<h1>{escape(chapter_title)}</h1>\n" + "\n".join(f"<p>{escape(paragraph)}</p>" for paragraph in paragraphs)
        files[name] = page(chapter_title, body, language)
        manifest.append(f'<item id="chapter{number:04d}" href="{name}" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="chapter{number:04d}"/>')
        navigation.append((name, chapter_title))

    files["nav.xhtml"] = page("目錄", '<nav epub:type="toc" id="toc"><h1>目錄</h1><ol>\n' + "\n".join(
        f'<li><a href="{name}">{escape(chapter_title)}</a></li>' for name, chapter_title in navigation) + "\n</ol></nav>", language)
    files["toc.ncx"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">\n'
        f'<head><meta name="dtb:uid" content="urn:uuid:{book_id}"/></head>\n<docTitle><text>{escape(title)}</text></docTitle>\n<navMap>\n'
        + "\n".join(f'<navPoint id="nav{order}" playOrder="{order}"><navLabel><text>{escape(chapter_title)}</text></navLabel>'
                    f'<content src="{name}"/></navPoint>' for order, (name, chapter_title) in enumerate(navigation, start=1))
        + "\n</navMap>\n</ncx>\n")
    files["content.opf"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="book-id">\n'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'<dc:identifier id="book-id">urn:uuid:{book_id}</dc:identifier>\n<dc:title>{escape(title)}</dc:title>\n'
        f'<dc:creator>{escape(author)}</dc:creator>\n<dc:language>{language}</dc:language>\n'
        '<meta property="dcterms:modified">2000-01-01T00:00:00Z</meta>\n</metadata>\n'
        '<manifest>\n' + "\n".join(manifest) + '\n</manifest>\n<spine toc="ncx">\n' + "\n".join(spine) + '\n</spine>\n</package>\n')

    container = ('<?xml version="1.0" encoding="UTF-8"?>\n'
                 '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n<rootfiles>\n'
                 '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>\n</rootfiles>\n</container>\n')
    with zipfile.ZipFile(output_path, "w") as archive:
        archive.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        archive.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
        for name, content in files.items():
            archive.writestr(f"OEBPS/{name}", content, compress_type=zipfile.ZIP_DEFLATED)
