from django.db import models

from novellib.model.base import NovellibModel


class WallpaperTab(NovellibModel):
    """一張桌布一列。file_name 是裝置上的檔名（轉檔後的圖），發布後不改；title 是上傳時的原檔名。
    original_suffix 為保留下來的原圖的副檔名，重新轉檔時從原圖再轉一次。
    fit_mode 與 dithered 為這張圖目前的轉檔方式；content_version 為轉檔後檔案內容雜湊的前段，重新轉檔後才變。"""

    class FitMode(models.TextChoices):
        CROP = "crop"
        FIT = "fit"

    file_name = models.CharField(max_length=128, unique=True)
    title = models.CharField(max_length=128)
    original_suffix = models.CharField(max_length=8)
    fit_mode = models.CharField(max_length=8, choices=FitMode.choices, default=FitMode.CROP)
    dithered = models.BooleanField(default=True)
    size_bytes = models.IntegerField()
    content_version = models.CharField(max_length=16)
    # 排列順序，小的在前；管理頁拖移後整組重編。裝置拿到的清單與管理頁都照這個順序。
    display_order = models.IntegerField(default=0)
    # 歸屬：0 是一般桌布，1 起算是第幾個時段；見 novellib.wallpaper_layout
    placement = models.IntegerField(default=0)

    class Meta(NovellibModel.Meta):
        db_table = "wallpaper_tab"
