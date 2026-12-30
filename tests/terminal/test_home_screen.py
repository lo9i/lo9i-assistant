"""/home: Home's sections with what the assistant last built, refreshed, added, edited, moved and removed."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from textual.widgets import Button, Input, Markdown, OptionList, SelectionList, Static, Switch, TextArea

from lo9i.core.agent import Conversation, HomeCard, HomeItem, HomeSection, SectionResult
from lo9i_terminal.home_text import describe, item_when, updated
from lo9i_terminal.tui.screens import ConfirmScreen, HomeScreen
from lo9i_terminal.tui.screens.home_section import HomeSectionScreen
from tests.terminal.conftest import wait_for

TODAY = date(2026, 10, 24)


def test_when_an_item_is_reads_as_the_web_app_says_it():
    assert item_when(HomeItem(title="a", time="09:00"), TODAY) == "09:00"
    assert item_when(HomeItem(title="a", date="2026-10-24"), TODAY) == "Today"
    assert item_when(HomeItem(title="a", date="2026-10-25", time="21:00"), TODAY) == "Tomorrow 21:00"
    assert item_when(HomeItem(title="a", date="2026-10-30"), TODAY) == "Fri 30 Oct"
    assert item_when(HomeItem(title="a"), TODAY) == ""


def test_a_section_says_what_it_found_or_why_it_has_nothing():
    section = HomeSection(id="c", title="Calendar", prompt="x")
    assert describe(HomeCard(section=section), TODAY) == "Not built yet: Refresh builds it."
    failed = SectionResult(
        section_id="c", title="Calendar", status="failed", error="the calendar didn't answer",
        items=[HomeItem(title="Dentist", time="09:30")], at="2026-10-24T08:00:00+00:00",
    )  # fmt: skip
    text = describe(HomeCard(section=section, result=failed), TODAY)
    assert "Couldn't build it:** the calendar didn't answer" in text and "- **Dentist** · 09:30" in text
    empty = SectionResult(section_id="c", title="Calendar", status="ok", note="Nothing today.", at="x")
    assert describe(HomeCard(section=section, result=empty), TODAY) == "_Nothing today._"


def test_an_item_with_an_address_links_its_title_instead_of_showing_it():
    section = HomeSection(id="hn", title="Hacker News", prompt="x")
    items = [
        HomeItem(title="CNC", subtitle="366 points", url="https://example.com/cnc"),
        HomeItem(title="Stone", subtitle="12 points · https://news.ycombinator.com/item?id=1"),
    ]
    result = SectionResult(section_id="hn", title="Hacker News", status="ok", items=items, at="x")
    text = describe(HomeCard(section=section, result=result), TODAY)
    assert "- [**CNC**](https://example.com/cnc) · 366 points" in text
    assert "- [**Stone**](https://news.ycombinator.com/item?id=1) · 12 points\n" in text + "\n"


def test_when_home_was_updated():
    now = datetime(2026, 10, 24, 12, 0, tzinfo=timezone(timedelta(hours=-3)))
    assert updated("2026-10-24T13:32:00+00:00", now) == "Updated 10:32"
    assert updated("2026-10-21T21:05:00+00:00", now) == "Updated Wed 21 Oct 18:05"
    assert updated("", now) == ""


async def test_home_shows_its_sections_and_keeps_current_while_its_open(app, client):
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/home", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, HomeScreen))
        screen = app.screen

        def body() -> str:
            return screen.query_one("#home-body", Markdown).source

        await wait_for(pilot, lambda: "**Dentist** · Av. Corrientes 1234 · 09:30" in body())
        assert client.home.watching and client.home.refreshes == [False]
        screen.query_one("#refresh", Button).press()
        await wait_for(pilot, lambda: client.home.refreshes == [False, True])
        screen.dismiss()
        await wait_for(pilot, lambda: not client.home.watching)


async def test_a_section_is_added_with_its_plugins_and_a_refusal_keeps_it_open(app, client):
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/home", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, HomeScreen))
        home = app.screen
        home.query_one("#add", Button).press()
        await wait_for(pilot, lambda: isinstance(app.screen, HomeSectionScreen))
        editor = app.screen
        editor.query_one("#home-section-name", Input).value = "Notes"
        editor.query_one("#home-section-prompt", TextArea).text = "My latest notes."
        editor.query_one("#home-section-plugins", SelectionList).select("notes")
        client.home.refusal = "Two sections can't have the same title."
        editor.query_one("#save", Button).press()
        message = editor.query_one("#home-section-message", Markdown)
        await wait_for(pilot, lambda: "same title" in message.source)
        client.home.refusal = ""
        editor.query_one("#save", Button).press()
        await wait_for(pilot, lambda: app.screen is home)
        assert [(s.title, s.plugins) for s in client.home.sections] == [
            ("Calendar", ["calendar"]),
            ("Notes", ["notes"]),
        ]
        await wait_for(pilot, lambda: "Not built yet" in home.query_one("#home-body", Markdown).source)


async def test_editing_a_section_keeps_the_width_and_fold_its_card_was_given(app, client):
    client.home.sections[0] = client.home.sections[0].model_copy(
        update={"columns": 2, "collapsed": True, "column": 1, "of_columns": 3}
    )
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/home", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, HomeScreen))
        home = app.screen
        await pilot.pause()
        home.query_one("#edit", Button).press()
        await wait_for(pilot, lambda: isinstance(app.screen, HomeSectionScreen))
        app.screen.query_one("#home-section-name", Input).value = "Agenda"
        app.screen.query_one("#save", Button).press()
        await wait_for(pilot, lambda: app.screen is home)
        assert [(s.title, s.columns, s.collapsed, s.column) for s in client.home.sections] == [("Agenda", 2, True, 1)]


async def test_a_section_built_by_code_says_so_and_changes_only_its_title(app, client):
    copilot = HomeSection(id="copilot", title="Copilot", prompt="The Copilot plan.", columns=2, coded=True)
    client.home.sections[0] = copilot
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/home", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, HomeScreen))
        home = app.screen
        await pilot.pause()
        home.query_one("#edit", Button).press()
        await wait_for(pilot, lambda: isinstance(app.screen, HomeSectionScreen))
        editor = app.screen
        assert not editor.query("#home-section-prompt") and not editor.query("#home-section-plugins")
        assert "built by lo9i's code" in str(editor.query_one("#home-section-note", Static).render()).lower()
        editor.query_one("#home-section-name", Input).value = "Copilot plan"
        editor.query_one("#save", Button).press()
        await wait_for(pilot, lambda: app.screen is home)
        [saved] = client.home.sections
        assert (saved.title, saved.prompt, saved.columns, saved.coded) == ("Copilot plan", "The Copilot plan.", 2, True)


async def test_sections_are_moved_removed_and_reset(app, client):
    client.home.sections.append(HomeSection(id="notes", title="Notes", prompt="x"))
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/home", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, HomeScreen))
        home = app.screen
        await pilot.pause()
        home.query_one("#down", Button).press()
        await wait_for(pilot, lambda: [s.id for s in client.home.sections] == ["notes", "calendar"])
        home.query_one("#remove", Button).press()
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
        await wait_for(pilot, lambda: [s.id for s in client.home.sections] == ["notes"])
        home.query_one("#reset", Button).press()
        await wait_for(pilot, lambda: isinstance(app.screen, ConfirmScreen))
        await pilot.press("y")
        await wait_for(pilot, lambda: [s.id for s in client.home.sections] == ["calendar"])


async def test_a_section_of_a_plugin_that_lists_its_day_can_ask_for_the_model(app, client):
    client.mcp.items["notes"] = replace(client.mcp.items["notes"], lists_today=True)
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/home", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, HomeScreen))
        home = app.screen
        home.query_one("#add", Button).press()
        await wait_for(pilot, lambda: isinstance(app.screen, HomeSectionScreen))
        editor = app.screen
        assert not editor.query_one("#home-section-model").display
        editor.query_one("#home-section-name", Input).value = "Notes"
        editor.query_one("#home-section-prompt", TextArea).text = "My latest notes."
        editor.query_one("#home-section-plugins", SelectionList).select("notes")
        await wait_for(pilot, lambda: editor.query_one("#home-section-model").display)
        note = editor.query_one("#home-section-model-note", Static)
        assert "notes's own list for the day, with no model call" in str(note.render())
        editor.query_one("#home-section-use-model", Switch).value = True
        await wait_for(pilot, lambda: "the model builds it" in str(note.render()))
        editor.query_one("#save", Button).press()
        await wait_for(pilot, lambda: app.screen is home)
        assert [(s.title, s.use_model) for s in client.home.sections] == [("Calendar", False), ("Notes", True)]


async def test_the_open_loops_card_lists_its_loops_to_mark_done_or_open_their_conversation(app, client):
    loops = HomeSection(id="loops", title="Open loops", prompt="Built by lo9i.", coded=True)
    client.home.sections = [*client.home.sections, loops]
    client.conversations.items = [
        Conversation("t1", "The bank", "2026-11-01T10:00:00+00:00", "2026-11-01T10:00:00+00:00")
    ]
    async with app.run_test(size=(140, 44)) as pilot:
        await pilot.click("#prompt")
        await pilot.press(*"/home", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, HomeScreen))
        screen = app.screen
        listed = screen.query_one("#home-list", OptionList)
        # The bill is left out, as the card leaves it out: it's the Expenses card's.
        await wait_for(pilot, lambda: listed.option_count == 3)
        assert "Call the bank" in str(listed.get_option_at_index(2).prompt)
        listed.highlighted = 2
        body = screen.query_one("#home-body", Markdown)
        await wait_for(pilot, lambda: "## Call the bank" in body.source and screen.query_one("#open").display)
        assert not screen.query_one("#edit").display
        screen.query_one("#open", Button).press()
        await wait_for(pilot, lambda: client.active_thread == "t1")
        await pilot.press(*"/home", "enter")
        await wait_for(pilot, lambda: isinstance(app.screen, HomeScreen))
        screen = app.screen
        listed = screen.query_one("#home-list", OptionList)
        await wait_for(pilot, lambda: listed.option_count == 3)
        listed.highlighted = 2
        await wait_for(pilot, lambda: screen.query_one("#done").display)
        screen.query_one("#done", Button).press()
        await wait_for(pilot, lambda: listed.option_count == 2)
        assert [o.status for o in client.proactive.loops] == ["open", "done"]
