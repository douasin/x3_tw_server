"""字型的補充檔：書裡用到、但裝置的閱讀字型檔沒有收的字，另外做成很小的字型檔交給裝置。

裝置的閱讀字型檔（每套字型每個字級一個，幾 MB 到十幾 MB）只收 MAIN_FONT_INTERVALS 那幾個範圍的字。
書裡出現範圍以外的字時，不重做那些大檔，而是把這些字做成 <字型>_<字級>-sup.cpfont，
裝置載入字型時一併載入，主字型沒有的字到補充檔裡找。

缺的字記在設定值（一份清單），補充檔由清單產生：
  - 書檔新增或內容變了，就讀那幾個書檔，把範圍以外、清單裡還沒有的字加進清單，再重新產生補充檔。
  - 一個字只要有一套字型的原始檔有它，就進清單；各套字型的補充檔只會有它自己原始檔有的字。
  - 八套字型的原始檔都沒有的字另外記一份，補不了，只是不必每次重查。

字型的原始檔放在 FONT_SOURCES_DIR（各字型一個資料夾，見 FAMILIES），補充檔寫到 SUPPLEMENTS_DIR/<字型>/。
轉檔用 novellib/cpfont_tools 裡從韌體複製來的程式，當成獨立的程式執行。

命令列：
  python -m novellib.font_supplement status            清單有幾個字、補充檔有哪些
  python -m novellib.font_supplement seed              從標準輸入讀字碼（一行一個 U+XXXX，# 開頭是註解）加進清單
  python -m novellib.font_supplement build             照清單重新產生每套字型的補充檔
  python -m novellib.font_supplement scan              讀書架上每一個書檔，把缺的字加進清單並重新產生補充檔
"""

import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from novellib import setting
from novellib.config import BASE_DIR, SHELF_DIR

FONT_SOURCES_DIR = Path(os.environ.get("NOVEL_FONT_SOURCES_DIR", BASE_DIR / "font_sources"))
SUPPLEMENTS_DIR = Path(os.environ.get("NOVEL_FONT_SUPPLEMENTS_DIR", BASE_DIR / "font_supplements"))
CONVERTER_DIR = Path(__file__).resolve().parent / "cpfont_tools"
# 裝置上的閱讀字型檔收的範圍（轉檔程式的範圍名稱），以及有哪些字級；和做那些字型檔時用的要一致
MAIN_FONT_INTERVALS = "cjk,latin-ext,punctuation,reading,symbols"
SIZES = "8,10,12,14,16,18"
# 裝置上的字型名稱: (一般的原始檔, 粗體的原始檔或 None)，路徑相對於 FONT_SOURCES_DIR
FAMILIES = {
    "LXGWWenKaiTC": ("LXGWWenKaiTC/LXGWWenKaiTC-Regular.ttf", "LXGWWenKaiTC/LXGWWenKaiTC-Medium.ttf"),
    "GenYoMinTW": ("GenYoMin/GenYoMin2TW-R.otf", "GenYoMin/GenYoMin2TW-B.otf"),
    "GenWanMinTW": ("GenWanMin/GenWanMin2TW-R.otf", "GenWanMin/GenWanMin2TW-SB.otf"),
    "SweiB2Sugar": ("SweiB2Sugar/SweiB2SugarCJKtc-Regular.ttf", "SweiB2Sugar/SweiB2SugarCJKtc-Bold.ttf"),
    "NotoSerifTC": ("NotoSerifCJKtc/NotoSerifCJKtc-Regular.otf", "NotoSerifCJKtc/NotoSerifCJKtc-Bold.otf"),
    "NotoSansTC": ("NotoSansCJKtc/NotoSansCJKtc-Regular.otf", "NotoSansCJKtc/NotoSansCJKtc-Bold.otf"),
    "TaipeiSansTC": ("TaipeiSansTC/TaipeiSansTCBeta-Regular.ttf", "TaipeiSansTC/TaipeiSansTCBeta-Bold.ttf"),
    "Huninn": ("jfOpenHuninn/jf-openhuninn-2.1.ttf", None),
}
SUPPLEMENT_MARK = "-sup"
FONT_FILE_SUFFIX = ".cpfont"
TAG_PATTERN = re.compile(r"<[^>]*>")
PAGE_SUFFIXES = (".xhtml", ".html")


def codepoints_of_setting(key):
    stored = setting.get_setting(key)
    return json.loads(stored) if stored else []


def supplement_codepoints():
    """補充檔要有的字（字碼，由小到大）。"""
    return codepoints_of_setting(setting.FONT_SUPPLEMENT_CODEPOINTS)


def unavailable_codepoints():
    """書裡用到、主字型沒有、每一套字型的原始檔也都沒有的字（字碼，由小到大）。"""
    return codepoints_of_setting(setting.FONT_UNAVAILABLE_CODEPOINTS)


def main_font_ranges():
    """裝置的閱讀字型檔收的字碼範圍 [(頭, 尾), ...]，由轉檔程式照 MAIN_FONT_INTERVALS 算出來。"""
    answer = subprocess.run(
        [sys.executable, "-c",
         "import json, fontconvert_sdcard; print(json.dumps(fontconvert_sdcard.resolve_intervals(%r)))" % MAIN_FONT_INTERVALS],
        cwd=CONVERTER_DIR, capture_output=True, text=True, check=True)
    return [tuple(pair) for pair in json.loads(answer.stdout)]


def codepoints_of_book_file(path):
    """一個書檔的每一頁（去掉標籤之後）用到的字碼。"""
    codepoints = set()
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if name.endswith(PAGE_SUFFIXES):
                text = html.unescape(TAG_PATTERN.sub("", archive.read(name).decode("utf-8", "replace")))
                codepoints.update(ord(character) for character in text)
    return codepoints


def codepoints_any_family_has(codepoints):
    """codepoints 裡至少有一套字型的原始檔有的那些。"""
    from fontTools.ttLib import TTFont

    wanted = set(codepoints)
    found = set()
    for regular, _bold in FAMILIES.values():
        found |= wanted & set(TTFont(FONT_SOURCES_DIR / regular, lazy=True).getBestCmap())
    return found


def intervals_text_of(codepoints):
    """字碼寫成轉檔程式的範圍，相鄰的併成一段：「(0x2460-0x2467),(0x249A-0x249A)」。"""
    runs = []
    for codepoint in sorted(codepoints):
        if runs and codepoint == runs[-1][1] + 1:
            runs[-1][1] = codepoint
        else:
            runs.append([codepoint, codepoint])
    return ",".join(f"(0x{first:X}-0x{last:X})" for first, last in runs)


def supplement_files_of(family):
    """這套字型現有的補充檔，依檔名排序。"""
    return sorted((SUPPLEMENTS_DIR / family).glob(f"*{SUPPLEMENT_MARK}{FONT_FILE_SUFFIX}"))


def build_supplements_of_every_family_and_store_version():
    """照清單重新產生每套字型每個字級的補充檔，換掉原有的，並把這一組補充檔的版本存進設定值。
    清單是空的時候把補充檔都拿掉。回傳 {字型: 產生了幾個檔}；某一套轉檔失敗時丟 RuntimeError，那一套原有的檔不動。"""
    codepoints = supplement_codepoints()
    built = {}
    for family, (regular, bold) in FAMILIES.items():
        family_dir = SUPPLEMENTS_DIR / family
        family_dir.mkdir(parents=True, exist_ok=True)
        new_files = []
        with tempfile.TemporaryDirectory() as converted_dir:
            if codepoints:
                command = [sys.executable, "fontconvert_sdcard.py"]
                if bold:
                    command += ["--regular", str(FONT_SOURCES_DIR / regular), "--bold", str(FONT_SOURCES_DIR / bold)]
                else:
                    command += [str(FONT_SOURCES_DIR / regular), "--style", "regular"]
                command += ["--intervals", intervals_text_of(codepoints), "--sizes", SIZES, "--name", family,
                            "--output-dir", converted_dir + "/"]
                result = subprocess.run(command, cwd=CONVERTER_DIR, capture_output=True, text=True, encoding="utf-8", errors="replace")
                if result.returncode:
                    raise RuntimeError(f"{family} 的補充檔轉檔失敗：{(result.stdout + result.stderr)[-800:]}")
                new_files = sorted(Path(converted_dir).glob(f"*{FONT_FILE_SUFFIX}"))
            new_names = {converted.stem + SUPPLEMENT_MARK + converted.suffix for converted in new_files}
            for converted in new_files:
                temporary = family_dir / (converted.stem + SUPPLEMENT_MARK + converted.suffix + ".part")
                shutil.copyfile(converted, temporary)
                os.replace(temporary, family_dir / (converted.stem + SUPPLEMENT_MARK + converted.suffix))
            for existing in supplement_files_of(family):
                if existing.name not in new_names:
                    existing.unlink()
        built[family] = len(new_files)
    setting.set_setting(setting.FONT_SUPPLEMENTS_VERSION, compute_supplements_version())
    return built


def compute_supplements_version():
    """這一組補充檔的版本：任何一個檔新增、拿掉或內容變了都會變；一個檔都沒有時是 -。"""
    lines = []
    for family in FAMILIES:
        for path in supplement_files_of(family):
            lines.append(f"{family}/{path.name} {hashlib.sha256(path.read_bytes()).hexdigest()[:16]}")
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:8] if lines else "-"


def supplements_version():
    """最後一次產生補充檔時存下的版本；還沒產生過時是 -。"""
    return setting.get_setting(setting.FONT_SUPPLEMENTS_VERSION) or "-"


def add_missing_characters_of_book_files_to_lists(paths):
    """讀這幾個書檔，把主字型沒有、清單裡也還沒有的字分別加進兩份清單：至少一套字型有的進補充檔的清單，
    每一套都沒有的進補不了的那一份。回傳（新加進補充檔清單的字碼, 新加進補不了那一份的字碼）。"""
    ranges = main_font_ranges()
    known = set(supplement_codepoints())
    unavailable = set(unavailable_codepoints())
    outside = set()
    for path in paths:
        for codepoint in codepoints_of_book_file(path):
            if codepoint < 0x20 or codepoint in known or codepoint in unavailable:
                continue
            if not any(first <= codepoint <= last for first, last in ranges):
                outside.add(codepoint)
    if not outside:
        return [], []
    available = codepoints_any_family_has(outside)
    if available:
        setting.set_setting(setting.FONT_SUPPLEMENT_CODEPOINTS, json.dumps(sorted(known | available)))
    if outside - available:
        setting.set_setting(setting.FONT_UNAVAILABLE_CODEPOINTS, json.dumps(sorted(unavailable | (outside - available))))
    return sorted(available), sorted(outside - available)


def add_missing_characters_of_book_files_and_rebuild_supplements(paths):
    """書檔新增或內容變了之後呼叫：把這幾個書檔裡缺的字加進清單；補充檔的清單有新的字時重新產生補充檔。
    沒有新的缺字時只讀這幾個書檔，不產生任何東西。回傳新加進補充檔清單的字碼。"""
    added, _unavailable = add_missing_characters_of_book_files_to_lists(paths)
    if added:
        build_supplements_of_every_family_and_store_version()
    return added


def add_missing_characters_and_rebuild_supplements_or_log_failure(relative_paths):
    """抓書工作登記完書檔之後呼叫，relative_paths 是新增或變動的書檔（相對於書架）。
    做的事同 add_missing_characters_of_book_files_and_rebuild_supplements；出錯時只印出來，不往外丟：
    書已經抓到、登記好了，讓抓書工作失敗重來只會白白再向來源站發請求。"""
    try:
        added = add_missing_characters_of_book_files_and_rebuild_supplements([SHELF_DIR / path for path in relative_paths])
        if added:
            print(f"字型補充檔：新增 {len(added)} 個字，已重新產生，版本 {supplements_version()}", flush=True)
    except Exception as error:  # 字型原始檔不在、轉檔程式失敗、磁碟寫不進去都算
        print(f"字型補充檔更新失敗：{error!r}", flush=True)


def add_codepoints_to_supplement_list(codepoints):
    """把字碼直接加進補充檔的清單（不檢查字型有沒有）；回傳清單現在有幾個字。"""
    merged = sorted(set(supplement_codepoints()) | set(codepoints))
    setting.set_setting(setting.FONT_SUPPLEMENT_CODEPOINTS, json.dumps(merged))
    return len(merged)


def main(argv):
    from novellib import db

    db.setup_django()
    command = argv[0] if argv else "status"
    if command == "seed":
        codepoints = [int(line.strip().removeprefix("U+"), 16) for line in sys.stdin
                      if line.strip() and not line.lstrip().startswith("#")]
        print("清單現在有", add_codepoints_to_supplement_list(codepoints), "個字")
    elif command == "build":
        print("產生的檔數：", build_supplements_of_every_family_and_store_version(), "｜版本", supplements_version())
    elif command == "scan":
        added, unavailable = add_missing_characters_of_book_files_to_lists(sorted(SHELF_DIR.rglob("*.epub")))
        print("新加進補充檔清單：", len(added), "｜新發現補不了的：", len(unavailable))
        if added:
            print("產生的檔數：", build_supplements_of_every_family_and_store_version(), "｜版本", supplements_version())
    print("補充檔的清單", len(supplement_codepoints()), "個字｜補不了的", len(unavailable_codepoints()), "個字｜版本", supplements_version())
    for family in FAMILIES:
        files = supplement_files_of(family)
        print(f"  {family}: {len(files)} 個檔，共 {sum(path.stat().st_size for path in files) / 1024:.0f} KB")


if __name__ == "__main__":
    main(sys.argv[1:])
