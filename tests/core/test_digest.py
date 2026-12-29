"""What the memory digest takes from the model: with nothing to put in a list, models leave it out or write an empty
text, and the rest of the digest still counts."""

import pytest
from pydantic import ValidationError

from lo9i.core.conversation.digest import MemoryDigest

_LISTS = ("profile_updates", "new_facts", "outdated_fact_ids", "open_items", "done_loop_ids")


def test_lists_left_out_are_empty():
    digest = MemoryDigest.model_validate({"episode_summary": "Trips", "open_items": [{"text": "Check in"}]})
    assert digest.new_facts == [] and digest.outdated_fact_ids == []
    assert [item.text for item in digest.open_items] == ["Check in"]


@pytest.mark.parametrize("name", _LISTS)
def test_an_empty_text_is_an_empty_list(name):
    assert getattr(MemoryDigest.model_validate({"episode_summary": "Trips", name: ""}), name) == []


def test_a_list_with_something_else_in_it_is_still_refused():
    with pytest.raises(ValidationError):
        MemoryDigest.model_validate({"episode_summary": "Trips", "new_facts": "Has a dog"})


def test_the_summary_is_still_required():
    with pytest.raises(ValidationError):
        MemoryDigest.model_validate({"new_facts": []})
