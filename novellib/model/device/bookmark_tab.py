from django.db import models

from novellib.model.base import NovellibModel


class BookmarkTab(NovellibModel):
    """一個書籤一列：reading_code 這份閱讀記錄在 volume_path 這個書檔標記的一個位置。
    spine_index / page_index / page_total 的意思和 progress_tab 相同。excerpt 是那個位置開頭的一小段文字，給人辨認用。"""

    reading_code = models.CharField(max_length=32, db_index=True)
    volume_path = models.CharField(max_length=255, db_index=True)
    spine_index = models.IntegerField()
    page_index = models.IntegerField()
    page_total = models.IntegerField(default=0)
    excerpt = models.CharField(max_length=120, blank=True)

    class Meta(NovellibModel.Meta):
        db_table = "bookmark_tab"
