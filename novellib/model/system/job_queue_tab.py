from django.db import models

from novellib.model.base import NovellibModel
from novellib.model.system.job_run_tab import JobRunTab


class JobQueueTab(NovellibModel):
    """工作佇列，一件工作一列。cron、手動觸發、回補都只投遞到這裡，由 worker 依序執行。
    params 為工作的參數；params_key 為排序後的 JSON 字串，同 job 同 key 未完成時不重複投遞。
    priority 小者先跑（每日排程 0、手動 10、回補 50）。"""

    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        DONE = "done"
        SKIPPED = "skipped"
        FAILED = "failed"
        CANCELLED = "cancelled"

    class Trigger(models.TextChoices):
        CRON = "cron"
        MANUAL = "manual"
        BACKFILL = "backfill"

    job_name = models.CharField(max_length=64, db_index=True)
    params = models.JSONField(default=dict)
    params_key = models.CharField(max_length=256, db_index=True)
    priority = models.IntegerField(default=10, db_index=True)
    trigger = models.CharField(max_length=8, choices=Trigger.choices, default=Trigger.CRON)
    status = models.CharField(max_length=16, choices=Status.choices, db_index=True)
    attempts = models.IntegerField(default=0)
    max_attempts = models.IntegerField(default=3)
    next_run_at = models.DateTimeField(db_index=True)
    enqueued_at = models.DateTimeField()
    started_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    note = models.TextField(blank=True)
    # 執行中的工作做到哪了，給人看的一句話；沒在執行時是空字串
    progress_text = models.TextField(blank=True)
    error_message = models.TextField(blank=True)
    job_run = models.ForeignKey(JobRunTab, on_delete=models.SET_NULL, null=True, related_name="queue_rows")

    class Meta(NovellibModel.Meta):
        db_table = "job_queue_tab"
