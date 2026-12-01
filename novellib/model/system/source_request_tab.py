from django.db import models

from novellib.model.base import NovellibModel


class SourceRequestTab(NovellibModel):
    """對來源站發的一次請求一列，用來算一段時間內發了幾次；只留最近 24 小時的。
    source 為來源的代號，requested_at 為發出的時間（伺服器當地時間）。"""

    source = models.CharField(max_length=32, db_index=True)
    requested_at = models.DateTimeField(db_index=True)

    class Meta(NovellibModel.Meta):
        db_table = "source_request_tab"
