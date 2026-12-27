"""Job tools and the scheduler: due runs, missed runs, unattended results, edits during runs."""

from datetime import UTC, datetime, timedelta

import pytest

from lo9i.core import notifications
from lo9i.core.jobs import store
from lo9i.core.jobs.schedule import next_runs
from lo9i.core.jobs.store import Job, JobError, RunRecord
from lo9i.daemon.scheduler import Scheduler
from tests.conftest import collect


async def _schedule(service, script, **args):
    script.call("schedule_job", **args).reply("scheduled")
    events = await collect(service.send(await service.session("owner", "cli"), "schedule it"))
    return events[1].output


async def test_schedule_job_validates_and_describes_the_next_runs(service, script):
    out = await _schedule(service, script, name="daily-news", schedule="0 9 * * *", task="Run the skill news-digest")
    assert out.startswith("Scheduled daily-news: next runs:") and "09:00" in out
    bad = await _schedule(service, script, name="x", schedule="every day", task="t")
    assert "Not a valid cron schedule" in bad


def test_next_run_is_computed_in_the_jobs_time_zone():
    after = datetime(2026, 9, 30, 11, 0, tzinfo=UTC)  # 08:00 in Buenos Aires
    run = next_runs("0 9 * * *", "America/Argentina/Buenos_Aires", after)[0]
    assert run.astimezone(UTC) == datetime(2026, 9, 30, 12, 0, tzinfo=UTC)


async def _job_due(service, script, minutes_ago: float, task="say hi"):
    await _schedule(service, script, name="daily-news", schedule="0 9 * * *", task=task)
    job = await store.load(service.store, "owner", "daily-news")
    assert job is not None
    now = datetime.now(UTC)
    job.next_run_at = (now - timedelta(minutes=minutes_ago)).isoformat()
    await store.save(service.store, job)
    return now


async def _run_tick(service, now) -> Job:
    scheduler = Scheduler(service)
    await scheduler.tick(now)
    for task in list(scheduler._running.values()):
        await task
    job = await store.load(service.store, "owner", "daily-news")
    assert job is not None
    return job


@pytest.mark.usefixtures("feed_keeps_every_kind")
async def test_due_job_runs_unattended_and_records_the_result(service, script):
    now = await _job_due(service, script, minutes_ago=1)
    script.reply("Here is today's summary.")
    job = await _run_tick(service, now)
    assert job.runs[-1].status == "ok" and "today's summary" in job.runs[-1].summary
    assert job.runs[-1].thread_id.startswith("job:daily-news:")
    assert datetime.fromisoformat(job.next_run_at) > now
    [told] = await notifications.recent(service.store, "owner")
    assert (told.kind, told.title, told.ok, told.thread_id) == ("job", "Job daily-news", True, "")
    assert (told.job, told.run_at) == ("daily-news", job.runs[-1].at)
    assert "today's summary" in told.text


async def test_a_job_runs_whole_reply_is_read_though_its_record_keeps_only_the_end(service, script):
    now = await _job_due(service, script, minutes_ago=1)
    long = "Headlines. " + "x" * 400 + " The end."
    script.reply(long)
    job = await _run_tick(service, now)
    run = job.runs[-1]
    assert len(run.summary) < len(long)
    assert await service.job_run_reply("owner", "daily-news", run.at) == long
    with pytest.raises(JobError, match="no run at"):
        await service.job_run_reply("owner", "daily-news", "2020-01-01T00:00:00+00:00")


@pytest.mark.usefixtures("feed_keeps_every_kind")
async def test_denied_action_marks_the_run_as_needing_attention(service, script):
    now = await _job_due(service, script, minutes_ago=1)
    script.call("bash", purpose="For the test.", command="rm -rf build").reply("couldn't clean up")
    job = await _run_tick(service, now)
    assert job.runs[-1].status == "needs attention"
    [told] = await notifications.recent(service.store, "owner")
    assert not told.ok and told.text.startswith("Needs attention: ")


@pytest.mark.usefixtures("feed_keeps_every_kind")
async def test_run_missed_beyond_the_grace_window_is_recorded_not_run_and_notified(service, script):
    now = await _job_due(service, script, minutes_ago=7 * 60)
    job = await _run_tick(service, now)
    assert job.runs[-1].status == "missed" and datetime.fromisoformat(job.next_run_at) > now
    [told] = await notifications.recent(service.store, "owner")
    assert (told.job, told.run_at, told.ok) == ("daily-news", job.runs[-1].at, False)
    assert told.text == "Missed: it was due while the assistant wasn't running (the computer was off or asleep)"


@pytest.mark.usefixtures("feed_keeps_every_kind")
async def test_a_run_that_starts_well_after_it_was_due_says_how_late(service, script):
    now = await _job_due(service, script, minutes_ago=125)
    script.reply("Here is today's summary.")
    await _run_tick(service, now)
    [told] = await notifications.recent(service.store, "owner")
    assert told.ok and told.text.startswith("Ran 2 h 5 min late: the assistant wasn't running when it was due")
    assert told.text.endswith("Here is today's summary.")


@pytest.mark.usefixtures("feed_keeps_every_kind")
async def test_a_run_on_time_says_nothing_about_when(service, script):
    now = await _job_due(service, script, minutes_ago=1)
    script.reply("Here is today's summary.")
    await _run_tick(service, now)
    [told] = await notifications.recent(service.store, "owner")
    assert told.text == "Here is today's summary."


async def test_list_update_and_delete(service, script):
    await _schedule(service, script, name="daily-news", schedule="0 9 * * *", task="t")
    script.call("update_job", name="daily-news", enabled=False).call("list_jobs").call(
        "delete_job", name="daily-news"
    ).reply("ok")
    events = await collect(service.send(await service.session("owner", "cli"), "manage"))
    outputs = [e.output for e in events if hasattr(e, "output")]
    assert "(paused)" in outputs[0] and "Paused, won't run until resumed (1):\n- daily-news" in outputs[1]
    assert outputs[2] == "Deleted daily-news."


async def test_a_job_has_a_title_shown_in_place_of_its_name(service, script):
    await _schedule(service, script, name="daily-news", schedule="0 9 * * *", task="t", title="Noticias del día")
    assert await store.titles(service.store, "owner") == {"daily-news": "Noticias del día"}
    script.call("update_job", name="daily-news", title="Noticias").call(
        "update_job", name="daily-news", task="u"
    ).reply("ok")
    await collect(service.send(await service.session("owner", "cli"), "retitle"))
    job = await store.load(service.store, "owner", "daily-news")
    assert job is not None and (job.name, job.label, job.task) == ("daily-news", "Noticias", "u")
    assert "- daily-news (Noticias): " in await _list(service, script)
    job.title = ""
    assert job.label == "daily-news"


async def _list(service, script, **args) -> str:
    script.call("list_jobs", **args).reply("ok")
    events = await collect(service.send(await service.session("owner", "cli"), "which jobs?"))
    return events[1].output


async def test_jobs_are_listed_as_active_paused_or_done(service, script):
    await _schedule(service, script, name="daily-news", schedule="0 9 * * *", task="news")
    await _schedule(service, script, name="weekly-report", schedule="0 9 * * 1", task="report")
    paused = await store.load(service.store, "owner", "weekly-report")
    assert paused is not None
    paused.enabled = False
    await store.save(service.store, paused)
    ran = RunRecord(datetime.now(UTC).isoformat(), "ok", "stretched")
    done = Job("stretch", "owner", "", "UTC", "say stretch", ran.at, enabled=False, runs=[ran], one_time=True)
    await store.save(service.store, done)
    assert [j.state for j in (paused, done)] == ["paused", "done"]

    listed = await _list(service, script)
    active, paused_part, done_part = listed.split("\n\n")
    assert active.startswith("Active, will run (1):\n- daily-news:") and "next run" in active
    assert paused_part.startswith("Paused, won't run until resumed (1):\n- weekly-report:")
    assert "next run" not in paused_part  # a paused job has no next run
    assert done_part.startswith("Done, one-time jobs that already ran (1):\n- stretch: ran once, finished")
    assert "stretched" in done_part
    only_active = await _list(service, script, state="active")
    assert "daily-news" in only_active and "weekly-report" not in only_active and "stretch" not in only_active
    assert await _list(service, script, state="done") != "No done jobs."


async def test_one_time_job_runs_once_then_turns_off(service, script):
    soon = (datetime.now(UTC) + timedelta(minutes=1)).isoformat(timespec="minutes")
    out = await _schedule(service, script, name="stretch", at=soon, task="say stretch")
    assert out.startswith("Scheduled stretch: runs once at")
    job = await store.load(service.store, "owner", "stretch")
    assert job is not None and job.one_time and job.schedule == ""
    due = datetime.fromisoformat(job.next_run_at) + timedelta(seconds=5)
    script.reply("Stretch!")
    scheduler = Scheduler(service)
    await scheduler.tick(due)
    for task in list(scheduler._running.values()):
        await task
    await scheduler.tick(due + timedelta(minutes=5))
    job = await store.load(service.store, "owner", "stretch")
    assert job is not None and not job.enabled and [r.status for r in job.runs] == ["ok"]


async def test_schedule_needs_exactly_one_future_timing(service, script):
    past = await _schedule(service, script, name="x", at="2020-01-01T09:00", task="t")
    assert "already passed" in past
    both = await _schedule(service, script, name="x", schedule="0 9 * * *", at="2030-01-01T09:00", task="t")
    assert "one of" in both
    neither = await _schedule(service, script, name="x", task="t")
    assert "one of" in neither


async def test_a_job_due_while_an_update_installs_is_kept_and_recorded_once_it_runs(service, script):
    now = await _job_due(service, script, minutes_ago=1)
    await service.hold_runs()
    job = await _run_tick(service, now)
    assert job.runs == [] and datetime.fromisoformat(job.next_run_at) > now
    [kept] = await service.held_runs("owner")
    assert kept.origin.kind == "job" and kept.thread_id.startswith("job:daily-news:")
    # At the next start the kept run isn't taken for one the daemon stopped in the middle of.
    await Scheduler(service).resume_interrupted()
    job = await store.load(service.store, "owner", "daily-news")
    assert job is not None and job.runs == []

    service.release_runs()
    script.reply("Here is today's summary.")
    await Scheduler(service).replay(kept)
    job = await store.load(service.store, "owner", "daily-news")
    assert job is not None and [(r.status, r.thread_id) for r in job.runs] == [("ok", kept.thread_id)]
    assert "today's summary" in job.runs[-1].summary and await service.held_runs("owner") == []
