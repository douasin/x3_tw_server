from django.db import models

from novellib.model.base import NovellibModel
from novellib.model.shelf.book_tab import BookTab


class LibraryBookTab(NovellibModel):
    """書庫裡的一本書一列：library_code 這個書庫包含 book 這本書。"""

    library_code = models.CharField(max_length=32, db_index=True)
    book = models.ForeignKey(BookTab, on_delete=models.CASCADE, related_name="library_rows")

    class Meta(NovellibModel.Meta):
        db_table = "library_book_tab"
        constraints = [
            models.UniqueConstraint(fields=["library_code", "book"], name="library_book_tab_library_book_uniq"),
        ]
