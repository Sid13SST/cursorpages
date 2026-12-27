from django.db import NotSupportedError, connections
from django.db.models import QuerySet
from django.db.models.query import ModelIterable

from . import cursors
from .exceptions import UnsupportedOrdering, UnsupportedQuerySet
from .ordering import keyset_filter, resolve_ordering, same_direction


class CursorPaginator:
    def __init__(
        self,
        queryset,
        per_page,
        ordering=None,
        tiebreaker=None,
        count=False,
        filter_style="auto",
    ):
        if per_page < 1:
            raise ValueError("per_page must be at least 1.")
        if filter_style not in {"auto", "row", "or"}:
            raise ValueError("filter_style must be 'auto', 'row' or 'or'.")
        check_queryset(queryset)
        self.queryset = queryset
        self.per_page = per_page
        self.count_enabled = count
        self.terms = resolve_ordering(queryset, ordering, tiebreaker)
        self.filter_style = self._resolve_filter_style(filter_style)

    def _resolve_filter_style(self, style):
        row_possible = same_direction(self.terms)
        if style == "row" and not row_possible:
            raise UnsupportedOrdering(
                "filter_style='row' needs every ordering term in the same direction."
            )
        if style == "auto":
            features = connections[self.queryset.db].features
            row_possible = row_possible and features.supports_tuple_lookups
            return "row" if row_possible else "or"
        return style

    @property
    def ordering(self):
        """The resolved ordering, tie-breaker included."""
        return tuple(term.order_by() for term in self.terms)

    def count(self):
        if not self.count_enabled:
            raise NotSupportedError(
                "CursorPaginator doesn't count rows. Pass count=True to allow it."
            )
        return self.queryset.count()

    def page(self, after=None, before=None):
        if after is not None and before is not None:
            raise ValueError("Pass either after or before, not both.")
        forward = before is None
        cursor = after if forward else before
        position = None if cursor is None else cursors.decode(self.terms, cursor)

        rows = list(self.page_queryset(position, forward))
        has_more = len(rows) > self.per_page
        rows = rows[: self.per_page]
        if not forward:
            rows.reverse()
        return CursorPage(rows, self, cursor, forward, has_more)

    def page_queryset(self, position=None, forward=True):
        """The rows of one page plus one, in the direction they are read."""
        queryset = self.queryset.order_by(
            *(term.order_by(forward) for term in self.terms)
        )
        # order_by() doesn't undo an earlier reverse().
        queryset.query.standard_ordering = True
        if position is not None:
            queryset = queryset.filter(
                keyset_filter(
                    self.terms,
                    position.values,
                    style=self.filter_style,
                    forward=forward,
                    inclusive=position.inclusive,
                )
            )
        return queryset[: self.per_page + 1]

    def cursor_for(self, instance):
        """The cursor for the position of `instance`, for use as after or before."""
        return cursors.encode(self.terms, instance)


class CursorPage:
    def __init__(self, object_list, paginator, cursor, forward, has_more):
        self.object_list = object_list
        self.paginator = paginator
        # The side we came from isn't queried: there was a row there when the
        # cursor was issued.
        came_from = cursor is not None
        self.has_next = has_more if forward else came_from
        self.has_previous = came_from if forward else has_more

        if object_list:
            first = paginator.cursor_for(object_list[0])
            last = paginator.cursor_for(object_list[-1])
        elif came_from:
            # Nothing left on this side. Turning around has to include the row
            # the cursor points at, since it isn't on this page.
            first = last = cursors.make_inclusive(cursor)
        self.next_cursor = last if self.has_next else None
        self.previous_cursor = first if self.has_previous else None

    def __repr__(self):
        return f"<{type(self).__name__} of {len(self)} objects>"

    def __len__(self):
        return len(self.object_list)

    def __iter__(self):
        return iter(self.object_list)

    def __getitem__(self, index):
        return self.object_list[index]

    def next_page(self):
        """The following page, or None if there isn't one."""
        return self.paginator.page(after=self.next_cursor) if self.has_next else None

    def previous_page(self):
        """The preceding page, or None if there isn't one."""
        if not self.has_previous:
            return None
        return self.paginator.page(before=self.previous_cursor)


def check_queryset(queryset):
    if not isinstance(queryset, QuerySet):
        raise UnsupportedQuerySet(
            f"Expected a QuerySet, got {type(queryset).__name__}."
        )
    query = queryset.query
    if query.is_sliced:
        raise UnsupportedQuerySet("Cannot paginate a sliced queryset.")
    if query.combinator:
        raise UnsupportedQuerySet(f"Cannot paginate a {query.combinator}() queryset.")
    if query.distinct:
        raise UnsupportedQuerySet("Cannot paginate a distinct() queryset.")
    if not issubclass(queryset._iterable_class, ModelIterable):
        raise UnsupportedQuerySet(
            "Cannot paginate values() or values_list(); paginate model instances."
        )
