"""docs/index.md, what lo9i already offers, lists everything it must, and the assistant gets it."""

import re

from lo9i.core.config import CHECKOUT
from lo9i.core.skills import store
from lo9i.core.skills.instructions import INDEX, render

_WEB = CHECKOUT / "clients/web/src"
# server.yaml sections read outside install.py (core/mcp/downloads.py).
_READ_ELSEWHERE = {"downloads"}


def _index() -> str:
    return INDEX.read_text(encoding="utf-8")


def test_every_doc_is_in_the_index_and_every_link_leads_to_one():
    docs = {p.name for p in INDEX.parent.glob("*.md")} - {INDEX.name}
    assert set(re.findall(r"\]\(([\w-]+\.md)\)", _index())) == docs


def test_every_page_message_is_in_the_index_and_none_that_is_gone():
    sources = [
        *(_WEB / "lib").glob("*.ts"),
        *(CHECKOUT / "src/lo9i/daemon/page_assets").glob("*.js"),
    ]
    messages = {m for p in sources for m in re.findall(r'"(lo9i:[a-z:-]+)"', p.read_text(encoding="utf-8"))}
    assert messages
    assert set(re.findall(r"`(lo9i:[a-z:-]+)`", _index())) == messages


def test_every_server_yaml_section_is_in_the_index():
    code = (CHECKOUT / "src/lo9i/core/mcp/install.py").read_text(encoding="utf-8")
    sections = set(re.findall(r'\bdata\.get\("(\w+)"', code)) - {"key", "label", "secret", "help", "optional"}
    listed = set(re.findall(r"`(\w+)`", _index()))
    assert sections | _READ_ELSEWHERE <= listed


def test_every_file_the_index_names_exists():
    named = re.findall(r"`((?:core|daemon|lib|tests|routes)/[^`]+)`", _index())
    roots = (CHECKOUT, CHECKOUT / "src/lo9i", _WEB)
    assert named and [n for n in named if not any((root / n).exists() for root in roots)] == []


def test_the_skill_gives_the_index_and_its_path(isolated_settings):
    shown = render(store.load("working-on-lo9i"))
    assert _index().strip() in shown and str(INDEX) in shown
    assert "{lo9i_" not in shown


def test_a_skill_of_the_users_is_given_as_written(isolated_settings, monkeypatch):
    monkeypatch.setattr("lo9i.core.config.settings.skills_dir", str(isolated_settings / "skills"))
    skill = store.save("mine", "d", "Look in {lo9i_checkout}.")
    assert render(skill) == "Look in {lo9i_checkout}."
