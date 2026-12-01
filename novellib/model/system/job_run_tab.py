from django.db import models

from novellib.model.base import NovellibModel


class JobRunTab(NovellibModel):
    """每次執行一列，是執行紀錄與來源狀態的唯一出處。
    target_date 為該次要抓的資料日期；無日期概念的 job 留 null。
    note 為人寫的處理記錄：為何觸發、預期結果、失敗後怎麼處理。"""

    class Status(models.TextChoices):
        RUNNING = "running"
        SUCCESS = "success"
        SKIPPED = "skipped"
        FAILED = "failed"

    class Trigger(models.TextChoices):
        CRON = "cron"
        MANUAL = "manual"
        BACKFILL = "backfill"

    job_name = models.CharField(max_length=64, db_index=True)
    source = models.CharField(max_length=32, db_index=True)
    target_date = models.DateField(null=True)
    trigger = models.CharField(max_length=8, choices=Trigger.choices, default=Trigger.CRON)
    started_at = models.DateTimeField(db_index=True)
    finished_at = models.DateTimeField(null=True)
    status = models.CharField(max_length=8, choices=Status.choices)
    rows_written = models.IntegerField(default=0)
    error_message = models.TextField(blank=True)
    note = models.TextField(blank=True)

    class Meta(NovellibModel.Meta):
        db_table = "job_run_tab"
