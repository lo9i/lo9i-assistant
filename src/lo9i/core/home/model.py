"""What Home is made of: its sections (the user's instructions) and each one's result, in one format for
every section, which the apps draw without knowing what the section is about."""

import datetime as dt
import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
# The widest a card can be: the columns the web app's Home has room for at its widest.
MAX_COLUMNS = 4
# More columns than any page has.
MOST_COLUMNS = 24
_URL = re.compile(r"^https?://\S+$")
# A place on a plugin's page: a relative path in it, like titles/12.
_PAGE_PATH = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_\-./]{0,199}$")


class HomeItem(BaseModel):
    """One thing the section shows: an event, an episode, a bill."""

    title: str = Field(description="What it is, in a few words: the event, the show or movie, the bill.")
    subtitle: str = Field(default="", description="One short line more, or empty: where, which episode, how much.")
    date: str = Field(default="", description="Its day as YYYY-MM-DD, or empty when it has none.")
    time: str = Field(default="", description="Its time of day as HH:MM, 24-hour, or empty when it has none.")
    url: str = Field(
        default="",
        description="The full http(s) address that opens it (the story, the event's page) when one was found, "
        "or empty. Only here, never in the title or subtitle.",
    )
    page_path: str = Field(
        default="",
        description="Where it is on its plugin's page, exactly as a tool gave it as its page_path (like titles/12), "
        "or empty. Never made up.",
    )

    @field_validator("date")
    @classmethod
    def _a_day(cls, value: str) -> str:
        if value and not _DAY.match(value):
            raise ValueError(f"{value!r} isn't a day as YYYY-MM-DD")
        if value:
            dt.date.fromisoformat(value)
        return value

    @field_validator("time")
    @classmethod
    def _a_time(cls, value: str) -> str:
        if value and not _TIME.match(value):
            raise ValueError(f"{value!r} isn't a time as HH:MM")
        return value

    @field_validator("url")
    @classmethod
    def _a_link(cls, value: str) -> str:
        if value and not _URL.match(value):
            raise ValueError(f"{value!r} isn't an http(s) address")
        return value

    @field_validator("page_path")
    @classmethod
    def _a_place(cls, value: str) -> str:
        """A path within the page: never another site, nor out of the page's folder."""
        if value and (not _PAGE_PATH.match(value) or ".." in value.split("/")):
            raise ValueError(f"{value!r} isn't a path on a plugin's page")
        return value


class SectionContent(BaseModel):
    """What one section of the user's Home page shows."""

    items: list[HomeItem] = Field(description="What was found, in the order to show it; empty for nothing.")
    note: str = Field(default="", description="One short line, or empty: that there's nothing today, or what failed.")


class HomeSection(BaseModel):
    """A section as the user wrote it."""

    # Unique within Home; "" for a new section, which gets one when saved.
    id: str = ""
    title: str
    # What to show, for the assistant.
    prompt: str
    # The plugins whose tools it reads; empty for every plugin's.
    plugins: list[str] = []
    # How many of the page's columns its card spans where the page has them: 0 for the apps to choose (two for a
    # busy one), up to MAX_COLUMNS.
    columns: int = Field(default=0, ge=0, le=MAX_COLUMNS)
    # Its card is folded down to its header.
    collapsed: bool = False
    # The column (from 1) the user left its card in, on a page of `of_columns`; 0 for the apps to choose, as they do on
    # a page with another number of them.
    column: int = Field(default=0, ge=0, le=MOST_COLUMNS)
    of_columns: int = Field(default=0, ge=0, le=MOST_COLUMNS)
    # A section of one plugin that lists its day (core/mcp/today.py) shows that list, without the model, unless this is
    # set: then the model builds it from `prompt`, as a section of a plugin without one.
    use_model: bool = False
    # Built by code (coded.py), not by the model: `prompt` says what it shows, and only its title, its width and whether
    # it's folded change. The daemon sets it, whatever an app sends.
    coded: bool = False


# ok: built. unavailable: none of its plugins is installed and on, so it wasn't built. failed: building it failed;
# the items are the last ones that were built.
Status = Literal["ok", "unavailable", "failed"]


class SectionResult(BaseModel):
    section_id: str
    title: str
    status: Status
    items: list[HomeItem] = []
    note: str = ""
    # Why it failed or wasn't built.
    error: str = ""
    # The plugin whose web page the section links to; "" for none.
    page: str = ""
    # When it was built or tried, ISO 8601.
    at: str


class HomeCard(BaseModel):
    section: HomeSection
    # None until it's built the first time.
    result: SectionResult | None = None


class HomePage(BaseModel):
    cards: list[HomeCard]
    # When the last refresh of every section ended, ISO 8601; "" before the first.
    updated_at: str = ""
    # A refresh is running; each section's result is saved as it's ready.
    refreshing: bool = False
    # The user moved, resized or collapsed its cards, so there's an original layout to go back to.
    laid_out: bool = False
