from django.db import models

from novellib.model.base import NovellibModel
from novellib.model.device.user_tab import UserTab
from novellib.model.shelf.book_tab import BookTab


class UserHiddenBookTab(NovellibModel):
    """用戶看不到的一本書一列。沒有列在這裡的書這位用戶都看得到，之後加進書架的書也是。"""

    user = models.ForeignKey(UserTab, on_delete=models.CASCADE, related_name="hidden_rows")
    book = models.ForeignKey(BookTab, on_delete=models.CASCADE, related_name="hidden_rows")

    class Meta(NovellibModel.Meta):
        db_table = "user_hidden_book_tab"
        constraints = [
            models.UniqueConstraint(fields=["user", "book"], name="user_hidden_book_tab_user_book_uniq"),
        ]
