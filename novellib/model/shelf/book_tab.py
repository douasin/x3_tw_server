from django.db import models

from novellib.model.base import NovellibModel


class BookTab(NovellibModel):
    """一本書一列。source 加 source_book_id 是來源端的身分；folder_name 是書架上的資料夾名，發布後不改。
    fetched_count 為已抓到的單位數：連載來源算章，分卷來源算卷。
    last_checked_at 為上次到來源查看的時間；last_changed_at 為上次真的抓到新內容的時間；
    next_check_at 為排程算出的下一次，null 表示不排。
    version 在這本書任何一個書檔新增或變動時加一，裝置用它判斷要不要往下問。"""

    class UpdateMode(models.TextChoices):
        AUTO = "auto"
        DAILY = "daily"
        WEEKLY = "weekly"
        MONTHLY = "monthly"
        PAUSED = "paused"

    source = models.CharField(max_length=16, db_index=True)
    source_book_id = models.CharField(max_length=64)
    folder_name = models.CharField(max_length=128)
    title = models.CharField(max_length=128)
    author = models.CharField(max_length=64, blank=True)
    cover_path = models.CharField(max_length=255, blank=True)
    update_mode = models.CharField(max_length=8, choices=UpdateMode.choices, default=UpdateMode.AUTO)
    fetched_count = models.IntegerField(default=0)
    last_checked_at = models.DateTimeField(null=True)
    last_changed_at = models.DateTimeField(null=True, db_index=True)
    next_check_at = models.DateTimeField(null=True, db_index=True)
    failure_count = models.IntegerField(default=0)
    version = models.IntegerField(default=0)

    class Meta(NovellibModel.Meta):
        db_table = "book_tab"
        constraints = [
            models.UniqueConstraint(fields=["source", "source_book_id"], name="book_tab_source_book_uniq"),
            models.UniqueConstraint(fields=["source", "folder_name"], name="book_tab_source_folder_uniq"),
        ]
