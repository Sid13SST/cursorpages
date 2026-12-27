from django.core.paginator import InvalidPage


class InvalidCursor(InvalidPage):
    """The cursor is malformed, tampered with, or belongs to another ordering."""


class UnsupportedOrdering(ValueError):
    """The ordering can't be turned into a keyset comparison."""


class UnsupportedQuerySet(ValueError):
    """The queryset can't be paginated with a cursor."""
