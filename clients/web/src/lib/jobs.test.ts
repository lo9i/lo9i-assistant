import { describe, expect, it } from "vitest";
import type { Job } from "./api/types";
import { byNextRun, every, label, local, runQuery, runsToday, summary } from "./jobs";

const job = (change: Partial<Job>): Job => ({
  name: "news",
  user_id: "owner",
  schedule: "0 9 * * *",
  timezone: "Europe/Madrid",
  task: "Send me the news",
  next_run_at: "2026-09-30T07:00:00+00:00",
  enabled: true,
  runs: [],
  one_time: false,
  on_new_mail: false,
  title: "",
  ...change,
});

describe("job text", () => {
  it("shows times in the job's time zone", () => {
    expect(local("2026-09-30T07:00:00+00:00", "Europe/Madrid")).toBe("Wed 30 Sep 09:00");
  });

  it("summarizes repeating, paused and finished jobs", () => {
    expect(summary(job({}))).toBe("0 9 * * * (Europe/Madrid) · next Wed 30 Sep 09:00");
    expect(summary(job({ enabled: false }))).toBe("0 9 * * * (Europe/Madrid) · paused");
    const done = job({
      one_time: true,
      enabled: false,
      runs: [{ at: "2026-09-30T07:00:00+00:00", status: "ok", summary: "", thread_id: "" }],
    });
    expect(summary(done)).toBe("once at Wed 30 Sep 09:00 · done");
  });
});

describe("label", () => {
  it("is the job's title, or its name without one", () => {
    expect(label(job({ title: "Noticias" }))).toBe("Noticias");
    expect(label(job({ title: "" }))).toBe("news");
  });
});

describe("every", () => {
  it("says how often a job runs", () => {
    expect(every(job({}))).toBe("Every day at 09:00");
    expect(every(job({ schedule: "0 8 * * 1-5" }))).toBe("At 08:00, Monday through Friday");
    expect(every(job({ schedule: "*/15 * * * *" }))).toBe("Every 15 minutes");
    expect(every(job({ one_time: true, schedule: "" }))).toBe("Once, on Wed 30 Sep 09:00");
  });

  it("describes jobs that run on new mail, with no next run", () => {
    const mail = job({ on_new_mail: true, schedule: "", next_run_at: "" });
    expect(every(mail)).toBe("On each new email");
    expect(summary(mail)).toBe("on each new email · waiting for mail");
    expect(summary({ ...mail, enabled: false })).toBe("on each new email · paused");
  });
});

describe("next run", () => {
  it("orders jobs soonest first, those with no next run last", () => {
    const jobs = [
      job({ name: "paused", enabled: false, next_run_at: "2026-09-01T07:00:00+00:00" }),
      job({ name: "mail", on_new_mail: true, next_run_at: "" }),
      job({ name: "later", next_run_at: "2026-10-02T07:00:00+00:00" }),
      job({ name: "soon", next_run_at: "2026-09-30T09:00:00+02:00" }),
    ];
    expect(byNextRun(jobs).map((j) => j.name)).toEqual(["soon", "later", "paused", "mail"]);
  });

  it("says whether a job runs today, in the user's time zone", () => {
    const now = new Date(2026, 8, 30, 12);
    const at = (day: number, hour: number) => new Date(2026, 8, day, hour).toISOString();
    expect(runsToday(job({ next_run_at: at(30, 23) }), now)).toBe(true);
    expect(runsToday(job({ next_run_at: at(31, 0) }), now)).toBe(false);
    expect(runsToday(job({ next_run_at: at(30, 23), enabled: false }), now)).toBe(false);
    expect(runsToday(job({ on_new_mail: true, next_run_at: "" }), now)).toBe(false);
  });
});

describe("runQuery", () => {
  it("opens a job's run on the Jobs page", () => {
    expect(runQuery("daily news", "2026-10-24T09:00:00+00:00")).toBe("?job=daily%20news&run=2026-10-24T09%3A00%3A00%2B00%3A00");
  });
});
