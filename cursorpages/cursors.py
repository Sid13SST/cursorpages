from hashlib import sha256
from typing import NamedTuple

from django.core import signing
from django.core.exceptions import ValidationError

from .exceptions import InvalidCursor


def get_signer():
    # Built on use: Signer reads SECRET_KEY, which may not be configured at import.
    # "." rather than the default ":" keeps cursors free of URL-reserved characters.
    return signing.Signer(sep=".", salt="cursorpages.cursor")


class Position(NamedTuple):
    values: tuple
    # Whether the page starts at the row itself instead of next to it.
    inclusive: bool


def fingerprint(terms):
    label = terms[0].field.model._meta.label
    ordering = ",".join(term.order_by() for term in terms)
    # Unkeyed, so that cursors survive a SECRET_KEY rotation; the payload is signed.
    return sha256(f"{label}:{ordering}".encode()).hexdigest()[:16]


def encode(terms, instance):
    values = [term.field.value_to_string(instance) for term in terms]
    return get_signer().sign_object({"o": fingerprint(terms), "v": values})


def make_inclusive(cursor):
    signer = get_signer()
    return signer.sign_object({**signer.unsign_object(cursor), "i": 1})


def decode(terms, cursor):
    try:
        payload = get_signer().unsign_object(cursor)
    except (signing.BadSignature, ValueError, TypeError, AttributeError) as error:
        raise InvalidCursor("The cursor is malformed or was tampered with.") from error
    if payload["o"] != fingerprint(terms):
        raise InvalidCursor("The cursor belongs to a different ordering.")
    try:
        values = tuple(
            term.field.to_python(value)
            for term, value in zip(terms, payload["v"], strict=True)
        )
    except (ValidationError, ValueError) as error:
        # A field changed type since the cursor was issued.
        raise InvalidCursor("The cursor no longer matches the model.") from error
    return Position(values, "i" in payload)
