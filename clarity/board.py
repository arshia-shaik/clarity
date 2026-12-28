"""Pinned questions. A board stores questions, never results, so each viewer's own access decides the numbers."""
import hashlib

from .semantic import LIBRARY

MAX_PINS = 8
STARTERS = [("Board meeting", "How the business is doing", "monitoring", (1, 0, 2, 5)),
            ("Sales team", "What sells, where and when", "storefront", (3, 4, 8, 13)),
            ("Customer health", "Who buys, and who comes back", "favorite", (9, 6, 14, 7))]


def slug(question):
    return hashlib.sha256(question.encode()).hexdigest()[:6]


REVIEWED = {item["q"]: item for item in LIBRARY}
BY_SLUG = {slug(q): q for q in REVIEWED}


def pin(question, sql=None):
    """A reviewed question is stored by name only, so its SQL always comes from the library."""
    return {"q": question, "sql": None if question in REVIEWED else sql}


def to_link(pins):
    """Only reviewed questions travel in a link, so a link can never carry SQL."""
    return ".".join(slug(p["q"]) for p in pins if p["sql"] is None)


def from_link(text):
    found = dict.fromkeys(BY_SLUG[s] for s in (text or "").split(".") if s in BY_SLUG)
    return [pin(q) for q in found][:MAX_PINS]
