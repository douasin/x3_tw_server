from django.db import models

from novellib.model.base import NovellibModel


class ReadingTimeTab(NovellibModel):
    """閱讀時間，一份閱讀記錄的一個時段的一本書一列：reading_code 在 bucket_start 起的那個時段裡讀了 book_id 這本書
    seconds 秒。book_id 是 0 時是不知道哪本書（開始記書之前的閱讀）。
    時段的長度見 novellib.reading_time.BUCKET_MINUTES；bucket_start 是伺服器的當地時間。
    沒有閱讀的時段沒有列。"""

    reading_code = models.CharField(max_length=32, db_index=True)
    bucket_start = models.DateTimeField(db_index=True)
    book_id = models.IntegerField(default=0)
    seconds = models.IntegerField(default=0)

    class Meta(NovellibModel.Meta):
        db_table = "reading_time_tab"
        constraints = [
            models.UniqueConstraint(fields=["reading_code", "bucket_start", "book_id"],
                                    name="reading_time_tab_reading_bucket_book_uniq"),
        ]
