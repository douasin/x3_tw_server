from django.db import models

from novellib.model.base import NovellibModel


class DeviceTab(NovellibModel):
    """一台裝置一列。device_code 為裝置自報的識別碼。
    library_code 決定這台同步哪些書，reading_code 決定這台的閱讀位置記在哪一份；
    兩台填相同的值就是共用，填不同的值就是分開。"""

    device_code = models.CharField(max_length=64, unique=True)
    library_code = models.CharField(max_length=32, default="default", db_index=True)
    reading_code = models.CharField(max_length=32, default="default", db_index=True)
    last_sync_at = models.DateTimeField(null=True)
    # 這台裝置的閱讀記錄檔交到哪：reading_log_id 是那個檔的代號（裝置建立檔案時產生），
    # reading_log_offset 是那個檔已經收下到第幾個位元組。代號換了就是另一個檔，從 0 起算
    reading_log_id = models.CharField(max_length=16, default="", blank=True)
    reading_log_offset = models.IntegerField(default=0)
    note = models.TextField(blank=True)

    class Meta(NovellibModel.Meta):
        db_table = "device_tab"
