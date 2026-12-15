"""Typing in the folder screen's tree: what was typed builds up, starts again after a pause, and cycles."""

from lo9i_terminal.tui.folder_tree import TYPED_RESET_SECONDS, TypeAhead

NAMES = ["docs", "README.md", "run.sh", "src", "server.py"]


def _typing() -> tuple[TypeAhead, list[float]]:
    now = [0.0]
    return TypeAhead(lambda: now[0]), now


def test_typing_goes_to_the_first_name_starting_with_what_was_typed():
    ahead, now = _typing()
    assert ahead.next("S", NAMES, -1) == 3
    now[0] += 0.2
    assert ahead.next("e", NAMES, 3) == 4
    now[0] += 0.2
    assert ahead.next("x", NAMES, 4) is None


def test_what_was_typed_is_forgotten_after_a_pause():
    ahead, now = _typing()
    ahead.next("s", NAMES, -1)
    now[0] += TYPED_RESET_SECONDS + 0.1
    assert ahead.next("r", NAMES, 3) == 1


def test_the_same_letter_again_goes_through_its_names():
    ahead, now = _typing()
    assert ahead.next("r", NAMES, -1) == 1
    now[0] += 0.1
    assert ahead.next("r", NAMES, 1) == 2
    now[0] += 0.1
    assert ahead.next("r", NAMES, 2) == 1
