"""Lightweight pagination utility for lists and tables."""

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class PageResult:
    """Paginated slice metadata and items."""

    items: list
    page: int
    per_page: int
    total: int

    @property
    def pages(self) -> int:
        return max(1, math.ceil(self.total / self.per_page)) if self.per_page > 0 else 1

    @property
    def has_prev(self) -> bool:
        return self.page > 1

    @property
    def has_next(self) -> bool:
        return self.page < self.pages

    @property
    def prev_num(self) -> int:
        return max(1, self.page - 1)

    @property
    def next_num(self) -> int:
        return min(self.pages, self.page + 1)


def paginate_sequence(items: list, page: int, per_page: int) -> PageResult:
    """Slice an in-memory sequence safely with bounded page numbers."""
    total = len(items)
    total_pages = max(1, math.ceil(total / per_page)) if per_page > 0 else 1
    current_page = min(max(1, page), total_pages)
    start = (current_page - 1) * per_page
    end = start + per_page
    return PageResult(
        items=items[start:end],
        page=current_page,
        per_page=per_page,
        total=total,
    )
