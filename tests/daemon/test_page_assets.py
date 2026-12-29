"""The look plugins' pages share (daemon/page_assets/page.css): the web app's own, which it can't load."""

import re
from pathlib import Path

import pytest

from lo9i.daemon.pages import SHARED

APP = Path(__file__).parents[2] / "clients/web/src/app.css"
# The pages' own, not the app's.
OWN = {"--color-tint"}


def _tokens(css: str, selector: str) -> dict[str, str]:
    """The custom properties of a top-level rule, by name, as written but for spaces."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found: dict[str, str] = {}
    for rule in re.findall(rf"^{re.escape(selector)} \{{(.*?)^\}}", css, flags=re.M | re.S):
        for name, value in re.findall(r"(--[\w-]+):([^;]+);", rule):
            found[name] = re.sub(r"\s+", " ", value).strip().replace("( ", "(").replace(" )", ")")
    return found


@pytest.mark.parametrize("selector", [":root", ':root[data-theme="light"]'])
def test_the_pages_colors_and_sizes_are_the_apps(selector):
    page, app = _tokens((SHARED / "page.css").read_text(), selector), _tokens(APP.read_text(), selector)
    assert page and {name: value for name, value in page.items() if name not in OWN} == {
        name: app.get(name) for name in page if name not in OWN
    }


def test_the_pages_css_uses_only_the_tokens_it_defines():
    css = (SHARED / "page.css").read_text()
    # A part's own, set by the page: a dot's color, how high the table and details are.
    assert set(re.findall(r"var\((--[\w-]+)", css)) - set(_tokens(css, ":root")) == {"--tone", "--split-height"}


def test_hidden_parts_stay_hidden_whatever_their_display():
    # Without this, a part with display: flex shows though it has the hidden attribute (the terminal's "Installing…").
    assert "[hidden] { display: none !important; }" in (SHARED / "page.css").read_text()


def test_the_pages_notes_are_never_red_text():
    css = (SHARED / "page.css").read_text()
    toasts = re.findall(r"^\.toast[^{]*\{([^}]*)\}", css, flags=re.M)
    assert toasts and "color: var(--color-text-primary)" in toasts[0] and not any("danger" in rule for rule in toasts)
