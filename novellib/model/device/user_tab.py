from django.db import models

from novellib.model.base import NovellibModel


class UserTab(NovellibModel):
    """線上閱讀的一位用戶一列。link_code 是這位用戶專屬連結裡的那一段，知道它就等於是這位用戶。
    reading_code 決定這位用戶的閱讀位置記在哪一份（progress_tab.reading_code）。
    enabled 為 false 時連結失效，閱讀記錄留著。last_seen_at 為最後一次用連結開頁面的時間。
    last_activity_at 為最後一次翻頁或捲動（閱讀位置存進來）的時間，用來算閱讀時間。
    reading_limit 為這位用戶的閱讀時間限制的設定，只存和預設不同的項目；reading_limit_state 為限制執行到哪的狀態。
    兩者的內容見 novellib.reading_limit。"""

    name = models.CharField(max_length=64)
    link_code = models.CharField(max_length=48, unique=True)
    reading_code = models.CharField(max_length=32, unique=True)
    enabled = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(null=True)
    last_activity_at = models.DateTimeField(null=True)
    reading_limit = models.JSONField(default=dict)
    reading_limit_state = models.JSONField(default=dict)

    class Meta(NovellibModel.Meta):
        db_table = "user_tab"
