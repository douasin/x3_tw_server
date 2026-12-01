from django.db import models

from novellib.model.base import NovellibModel
from novellib.model.shelf.book_tab import BookTab


class VolumeTab(NovellibModel):
    """一個書檔一列，是書架資料夾的索引；書的內容以檔案為準，這張表可以掃描資料夾重建。
    path 為書架內的相對路徑（來源/資料夾名/檔名），發布後不改。
    content_version 為檔案內容雜湊的前段：封存的檔不變，未滿的檔更新後才變。
    first_chapter / last_chapter 為這個檔實際包含的章節範圍；沒有章節編號的來源留 null。
    sealed 為 true 的檔不再重寫。"""

    book = models.ForeignKey(BookTab, on_delete=models.CASCADE, related_name="volumes")
    path = models.CharField(max_length=255, unique=True)
    title = models.CharField(max_length=160)
    size_bytes = models.IntegerField()
    content_version = models.CharField(max_length=16)
    first_chapter = models.IntegerField(null=True)
    last_chapter = models.IntegerField(null=True)
    sealed = models.BooleanField(default=False)
    display_order = models.IntegerField(default=0, db_index=True)

    class Meta(NovellibModel.Meta):
        db_table = "volume_tab"
