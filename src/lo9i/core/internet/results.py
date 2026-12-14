from dataclasses import dataclass


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str


@dataclass(frozen=True)
class Page:
    url: str
    title: str
    text: str
    # Read from an HTML page, so a browser may get more of it (core/internet/service.py).
    html: bool = False
