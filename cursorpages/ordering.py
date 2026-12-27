from typing import NamedTuple

from django.core.exceptions import FieldDoesNotExist
from django.db.models import F, Field, Q
from django.db.models.fields.tuple_lookups import (
    Tuple,
    TupleGreaterThan,
    TupleGreaterThanOrEqual,
    TupleLessThan,
    TupleLessThanOrEqual,
)

from .exceptions import UnsupportedOrdering

TUPLE_LOOKUPS = {
    "lt": TupleLessThan,
    "lte": TupleLessThanOrEqual,
    "gt": TupleGreaterThan,
    "gte": TupleGreaterThanOrEqual,
}


class Term(NamedTuple):
    field: Field
    descending: bool

    @property
    def name(self):
        return self.field.attname

    def order_by(self, forward=True):
        return f"-{self.name}" if self.descending == forward else self.name

    def operator(self, forward, inclusive=False):
        """The lookup selecting rows past this term's value."""
        return ("lt" if self.descending == forward else "gt") + "e" * inclusive


def resolve_ordering(queryset, ordering=None, tiebreaker=None):
    """Return the total ordering for `queryset` as a tuple of Terms."""
    opts = queryset.model._meta
    query = queryset.query
    # QuerySet.reverse() only flips a flag, so it has to be read separately.
    flipped = False
    if ordering is not None:
        names = [ordering] if isinstance(ordering, str) else list(ordering)
    elif query.extra_order_by:
        raise UnsupportedOrdering("extra(order_by=...) is not supported.")
    else:
        names = list(query.order_by)
        if not names and query.default_ordering:
            names = list(opts.ordering or ())
        flipped = not query.standard_ordering

    terms = []
    for name in names or ["pk"]:
        terms.extend(_parse(opts, name, flipped))

    present = {term.name for term in terms}
    terms.extend(
        Term(field, terms[-1].descending)
        for field in _tiebreaker_fields(opts, tiebreaker)
        if field.attname not in present
    )
    return tuple(terms)


def _parse(opts, name, flipped):
    if not isinstance(name, str):
        raise UnsupportedOrdering(
            f"Cannot order by the expression {name!r}; use a field name."
        )
    if name.lstrip("-") == "?":
        raise UnsupportedOrdering("Random ordering has no stable position.")
    descending = name.startswith("-") != flipped
    name = name.removeprefix("-")
    if name == "pk":
        # More than one field when the primary key is composite.
        return [Term(field, descending) for field in opts.pk_fields]
    if "__" in name:
        raise UnsupportedOrdering(f"Cannot order by the related lookup {name!r}.")
    return [Term(_get_field(opts, name), descending)]


def _get_field(opts, name):
    try:
        field = opts.get_field(name)
    except FieldDoesNotExist:
        field = None
    if field is None or not getattr(field, "column", None):
        raise UnsupportedOrdering(f"{name!r} is not a column of {opts.label}.")
    if field.is_relation and name != field.attname:
        # order_by("author") means the related model's Meta.ordering.
        raise UnsupportedOrdering(
            f"Cannot order by the relation {name!r}; use {field.attname!r}."
        )
    if field.null:
        # NULL never satisfies < or >, so those rows would silently disappear.
        raise UnsupportedOrdering(f"Cannot order by the nullable field {name!r}.")
    return field


def _tiebreaker_fields(opts, tiebreaker):
    if tiebreaker is None or tiebreaker == "pk":
        return opts.pk_fields
    field = _get_field(opts, tiebreaker)
    if not field.unique:
        raise UnsupportedOrdering(f"The tie-breaker {tiebreaker!r} is not unique.")
    return [field]


def same_direction(terms):
    return len({term.descending for term in terms}) == 1


def keyset_filter(terms, values, *, style, forward=True, inclusive=False):
    """
    Match the rows after `values` in the ordering (before them if not `forward`).
    `inclusive` also matches the row at `values`.
    """
    names = [term.name for term in terms]
    if style == "row" and len(terms) > 1:
        lookup = TUPLE_LOOKUPS[terms[0].operator(forward, inclusive)]
        return lookup(Tuple(*map(F, names)), tuple(values))

    condition = Q()
    equal = Q()
    for i, (term, value) in enumerate(zip(terms, values, strict=True), 1):
        operator = term.operator(forward, inclusive and i == len(terms))
        condition |= equal & Q((f"{term.name}__{operator}", value))
        equal &= Q((term.name, value))
    if len(terms) > 1:
        # Redundant, but the OR chain alone gives the database no index range.
        first = Q((f"{names[0]}__{terms[0].operator(forward, True)}", values[0]))
        condition = first & condition
    return condition
