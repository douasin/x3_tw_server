"""書的來源。這個版本的書都是使用者自己匯入的，只有一種來源。"""

import re

SOURCE_LOCAL = "local"
SOURCE_LABELS = {SOURCE_LOCAL: "匯入"}

# 檔案系統不允許出現在檔名裡的半形字元，各自換成它的全形
FULL_WIDTH_OF_FORBIDDEN_CHARACTERS = str.maketrans('\\/:*?"<>|', "＼／：＊？＂＜＞｜")


def folder_name_from_title(title):
    """書名轉成資料夾名：空白換成底線，檔案系統不允許的半形字元換成全形。"""
    return re.sub(r"\s+", "_", title.strip()).translate(FULL_WIDTH_OF_FORBIDDEN_CHARACTERS)
