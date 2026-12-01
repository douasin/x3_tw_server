from django.db import models

from novellib.model.base import NovellibModel


class ProgressTab(NovellibModel):
    """一筆閱讀位置一列：reading_code 這份閱讀記錄在 volume_path 這個書檔讀到哪。
    spine_index / page_index / page_total 為裝置回報的原值：第幾個 spine 項目、該項目的第幾頁、該項目的總頁數。
    text_offset 為那一頁第一個字在這個 spine 項目裡是第幾個字（從 0 起算）：算 <body> 裡的每一個字元，標籤之間的空白也算，
    head / style / script / title / rp 裡的不算；和排版無關，換裝置時用它找回同一處。回報的一方沒有給時是 null。
    device_code 為最後回報這一筆的裝置。"""

    reading_code = models.CharField(max_length=32, db_index=True)
    volume_path = models.CharField(max_length=255, db_index=True)
    spine_index = models.IntegerField()
    page_index = models.IntegerField()
    page_total = models.IntegerField(default=0)
    text_offset = models.IntegerField(null=True)
    device_code = models.CharField(max_length=64)
    reported_at = models.DateTimeField()

    class Meta(NovellibModel.Meta):
        db_table = "progress_tab"
        constraints = [
            models.UniqueConstraint(fields=["reading_code", "volume_path"], name="progress_tab_reading_volume_uniq"),
        ]
