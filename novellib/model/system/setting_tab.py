from django.db import models

from novellib.model.base import NovellibModel


class SettingTab(NovellibModel):
    """執行期可調的設定，一鍵一列（worker.paused、schedule.daily_unread_chapters…）。值一律存字串，讀取端自行轉型。"""

    key = models.CharField(max_length=64, unique=True)
    value = models.CharField(max_length=256, blank=True)

    class Meta(NovellibModel.Meta):
        db_table = "setting_tab"
