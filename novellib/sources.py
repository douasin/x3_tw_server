"""書的來源。這個版本的書都是使用者自己匯入的，只有一種來源。"""

import re

SOURCE_LOCAL = "local"
SOURCE_LABELS = {SOURCE_LOCAL: "匯入"}

FORBIDDEN_FOLDER_CHARACTERS = re.compile(r'[\\/:*?"<>|]')


def folder_name_from_title(title):
    """書名轉成資料夾名：空白換成底線，去掉檔案系統不允許的字元。"""
    return FORBIDDEN_FOLDER_CHARACTERS.sub("", re.sub(r"\s+", "_", title.strip()))
