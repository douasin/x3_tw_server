from django.db import models


class NovellibModel(models.Model):
    """所有 table 共用的抽象基底：建立與更新時間戳、app_label。"""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        app_label = "novellib"
