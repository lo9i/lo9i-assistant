"""A page's relative links come out joined to the address the page ended at, as a browser joins them, whichever
engine read it (the plain download, Obscura and Chromium all extract with html_to_markdown)."""

from lo9i.core.internet.fetch import html_to_markdown

_PAGE = "https://en.wikipedia.org/wiki/Rust_(programming_language)"
_FILLER = "Rust is a general-purpose programming language. " * 10


def _html(links: str, head: str = "") -> str:
    return f"<html><head>{head}</head><body><article><p>{_FILLER}{links}</p></article></body></html>"


def test_relative_links_are_joined_to_the_page_not_the_site():
    text = html_to_markdown(
        _html(
            '<a href="#cite_note-1">[1]</a> <a href="./Cargo">Cargo</a> <a href="Ferris">Ferris</a> '
            '<a href="../Mozilla">Mozilla</a> <a href="/wiki/LLVM">LLVM</a> <a href="https://rust-lang.org/">site</a>'
        ),
        _PAGE,
    )
    assert f"(<{_PAGE}#cite_note-1>)" in text  # markdown wraps an address with parentheses in <>
    assert "(https://en.wikipedia.org/wiki/Cargo)" in text
    assert "(https://en.wikipedia.org/wiki/Ferris)" in text
    assert "(https://en.wikipedia.org/Mozilla)" in text
    assert "(https://en.wikipedia.org/wiki/LLVM)" in text
    assert "(https://rust-lang.org/)" in text
    assert "https://en.wikipedia.org#" not in text


def test_a_base_href_is_what_links_are_joined_to():
    text = html_to_markdown(_html('<a href="guide">guide</a>', '<base href="/docs/v2/">'), _PAGE)
    assert "(https://en.wikipedia.org/docs/v2/guide)" in text


def test_without_an_address_links_stay_as_written():
    """An email's HTML has no address to join to."""
    assert "(#top)" in html_to_markdown(_html('<a href="#top">top</a>'), "")
