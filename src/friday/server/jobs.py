"""The job loop (DESIGN §3.3 step 5, §15.6): a thread waking every 30 s that runs what is due, catching up once
after downtime. `job_runs` remembers when each job last ran.

- `config` (every minute, first, also before Friday is set up): apply `friday.toml` when it changed
  (`server/config.py`).
- `nightly` (at `jobs.nightly_replan_at`): close yesterday (assumed progress), materialize series, refit the
  learned energy map, back up the database, then a cold replan.
- `tick` (every `jobs.tick_replan_min`): a warm replan if a block boundary passed since the last plan.
- `questions` (hourly): draw the day's comparison questions for the evening review, within the budget.
- `clashes` (nightly, from the night after Friday first runs): what each rule the plan violates is up against, and
  why, kept for the Inbox's "Which should win?" (`commands/rules.find_clashes`).
- `sync` (every minute): read the sources that are due and make suggestions (`commands/fetching.py`).
- `publish` (every minute): put a changed plan on the "Friday" Google calendar, debounced (`commands/google.py`).
- `meals` (every minute, acting once a day): what's learned of the meals your rules leave to Friday, applied
  (`commands/eating.decide`).
- `updates` (every minute, acting at launch and once a day): a downloaded Friday looks for a newer version
  (`commands/updates.py`).
"""

import logging
import os
import sqlite3
import threading
from collections.abc import Callable
from datetime import date, timedelta
from functools import partial
from pathlib import Path
from typing import Any

from friday.commands import updates
from friday.commands.eating import decide
from friday.commands.eventwrites import write_events
from friday.commands.fetching import failing_sources, gone_calendars, returned_calendars, sync
from friday.commands.gmail_app import mailboxes
from friday.commands.google import publish_plan
from friday.commands.learned import learn_nightly
from friday.commands.pointless import archive_pointless
from friday.commands.rating import rate_upcoming
from friday.commands.refit import prepare_questions
from friday.commands.registry import run
from friday.commands.rules import find_clashes
from friday.commands.series import DAY_START_MOVED
from friday.commands.sizes import decide_again
from friday.commands.unsent import NEEDS_OK, QUIET_MIN, failed_writes, waiting_writes, why_waiting
from friday.core.db import connect, one
from friday.core.items import FieldError
from friday.core.paths import config_path
from friday.core.plain import SIGN_IN_GONE, kept, passing
from friday.core.settings import VIEW_ONLY, minutes_of
from friday.core.time import device_zone, format_utc, local_midnight, parse_utc, to_local, to_utc
from friday.integrations import sync as integrations
from friday.integrations.instructions import read_instructions
from friday.planner.store import current_plan, kv_get, kv_set, load_settings
from friday.server.config import apply_config
from friday.server.events import Hub
from friday.server.worker import Supervisor, set_problem
from friday.sync.google_auth import EVENTS_SCOPE, GMAIL_SCOPE, accounts, connected

log = logging.getLogger("friday.jobs")
WAKE_S = 30


class JobLoop:
    def __init__(self, db_path: Path, hub: Hub, supervisor: Supervisor | None, clock: Callable[[], int]):
        self.db_path, self.hub, self.supervisor, self.clock = db_path, hub, supervisor, clock
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self.loop, name="friday-jobs", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        """A job mid-way (a sync waiting on Google) isn't waited out at shutdown: the thread goes with the process, and
        the job runs again at the next start. What a sync had written stays (each event on its own): one it had kept
        and not yet suggested is still to read then (suggesting.store)."""
        self.stopping.set()
        integrations.READ_NOW.set()
        self.thread.join(1)

    def loop(self) -> None:
        conn = connect(self.db_path)
        while not self.stopping.is_set():
            try:
                run_due(conn, self.clock(), self.hub, self.supervisor, self.db_path.parent / "backups")
            except Exception:  # the database held too long, say: tried again next time, not the thread ended
                log.exception("the job loop")
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            self.rest()
        conn.close()

    def rest(self) -> None:
        """WAKE_S, or less when you've asked for the integrations to be read (`integrations.read_soon`): woken, it
        lets the command that asked commit first."""
        if integrations.READ_NOW.wait(WAKE_S) and not self.stopping.is_set():
            integrations.READ_NOW.clear()
            self.stopping.wait(integrations.SETTLE_S)


def run_due(
    conn: sqlite3.Connection, now_utc: int, hub: Hub, supervisor: Supervisor | None, backups: Path, user_id: int = 1
) -> list[str]:
    """Run every job that is due; returns their names. Before Friday is set up, only the settings file is read, which
    may be what sets it up, or what took it apart (24 Dec, the second audit: the timezone gone, neither mending the
    file nor deleting it was noticed)."""
    settings = load_settings(conn, user_id)
    ran = []
    jobs = (
        ("config", every_minute, config),  # first: the jobs after it go by what it changed
        ("zone", every_minute, follow_zone),  # then this: everything after it reads the day in Friday's zone
        ("nightly", nightly_due, nightly),
        ("day_start_repeats", every_minute, follow_old_day_start),
        ("tick", tick_due, tick),
        ("questions", questions_due, questions),
        ("clashes", nightly_due, clashes),
        # before the calendars and mail: quick, and a first read of a Mac's calendars (hundreds of events) took
        # minutes, which the integrations waited behind (11 Nov, Friday Test)
        ("integrations", every_minute, sync_integrations),
        ("sync", every_minute, sync_sources),
        ("publish", every_minute, publish),
        ("event_writes", every_minute, send_event_writes),
        ("ratings", every_minute, rate_events),
        ("meals", every_minute, decide_meals),
        ("pointless", every_minute, archive_pointless_work),
        ("updates", every_minute, look_for_updates),
    )
    for name, is_due, job in jobs:
        if name != "config" and (settings["time"].timezone is None or settings["sleep"] is None):
            break
        banners = kv_get(conn, "server_problems", {}, user_id)
        try:  # whether it's due too: one raising there (a time that can't be read) stopped every job after it
            if not (is_due(last_run(conn, name, user_id), now_utc, settings) or asked(conn, name, user_id)):
                continue
            job(conn, now_utc, settings, hub, supervisor, backups, user_id)
            record(conn, name, now_utc, user_id, None)
        except Exception as error:  # one failing job mustn't stop the others or the loop
            log.exception("job %s", name)
            record(conn, name, now_utc, user_id, f"{type(error).__name__}: {error}")
        ran.append(name)
        if kv_get(conn, "server_problems", {}, user_id) != banners:
            # whichever job it was, raised or not (24 Dec, the second audit: three set or cleared one without a word,
            # and the open page showed it late, or after it was over)
            hub.publish("status.changed")
        if name == "config":
            settings = load_settings(conn, user_id)
    return ran


ASKED = {"integrations": "integrations_now"}  # due at once when you asked, not only once its minute is up


def asked(conn: sqlite3.Connection, name: str, user_id: int) -> bool:
    return name in ASKED and bool(kv_get(conn, ASKED[name], False, user_id))


def last_run(conn: sqlite3.Connection, name: str, user_id: int) -> int | None:
    found = one(conn, "SELECT last_run_utc FROM job_runs WHERE user_id = ? AND name = ?", [user_id, name])
    return parse_utc(found["last_run_utc"]) if found and found["last_run_utc"] else None


def record(conn: sqlite3.Connection, name: str, now_utc: int, user_id: int, error: str | None) -> None:
    conn.execute(
        "INSERT INTO job_runs (user_id, name, last_run_utc, last_status, last_error) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (user_id, name) DO UPDATE SET last_run_utc = excluded.last_run_utc, "
        "last_status = excluded.last_status, last_error = excluded.last_error",
        [user_id, name, format_utc(now_utc), "error" if error else "ok", error],
    )


def nightly_due(last: int | None, now_utc: int, settings: dict[str, Any]) -> bool:
    """Due once the latest scheduled time has passed since the last run (so a missed night runs on start)."""
    tz, at = settings["time"].timezone, minutes_of(settings["jobs"].nightly_replan_at)
    today = to_local(now_utc, tz).date()
    scheduled = to_utc(local_midnight(today) + timedelta(minutes=at), tz)
    if scheduled > now_utc:
        scheduled = to_utc(local_midnight(today - timedelta(days=1)) + timedelta(minutes=at), tz)
    return last is None or last < scheduled


def tick_due(last: int | None, now_utc: int, settings: dict[str, Any]) -> bool:
    # at most once a minute: 0 or less replanned at every pass of the loop
    return last is None or now_utc - last >= max(1, settings["jobs"].tick_replan_min)


def follow_zone(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """Friday's time zone follows this Mac's (25 Nov, the user: "friday doesn't change timezones automatically": the Mac
    was on Chicago time and Friday still on New York's). When the Mac's zone changes, or first differs from Friday's,
    Friday's changes to it, as a change of yours would (whole-day events keep their dates, a class its real moment) and
    in the change list; a zone you set by hand stands until the Mac's changes again. Seen only once it's followed: one
    that couldn't be, the database busy, is followed at the next minute (23 Dec, the audit: written down first, it
    never was). In the Mac app only: tests and demos keep the zone they were given."""
    if not os.environ.get("FRIDAY_APP_VERSION"):
        return
    zone = device_zone()
    if zone is None or zone == kv_get(conn, "device_zone", None, user_id):
        return
    if zone != settings["time"].timezone:
        try:
            run(conn, "settings_set", {"key": "time", "value": {"timezone": zone}}, now_utc=now_utc, actor="job",
                user_id=user_id, provisional=False)  # fmt: skip
        except FieldError as refused:  # friday.toml sets the zone, and stands: asked once, not every minute
            log.info("this computer's time zone isn't followed: %s", refused)
        else:
            hub.publish("items.changed")
            if supervisor is not None:
                supervisor.request(0, reason="time zone")
    kv_set(conn, "device_zone", zone, user_id)


def nightly(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """Each step is run whatever became of the one before (23 Dec, the audit: `materialize` failed every night on a
    pause left behind, and no night was learned from, backed up or planned after it). The first failure is raised at
    the end, so it's written down (`job_runs`, Settings → Diagnose)."""
    failed: list[Exception] = []

    def step(name: str, work: Callable[[], Any]) -> None:
        try:
            work()
        except Exception as error:
            log.exception("nightly, %s", name)
            failed.append(error)

    for name in ("close_day", "materialize"):
        step(name, partial(run, conn, name, {}, now_utc=now_utc, actor="job", user_id=user_id, provisional=False))
    step("learning", lambda: learn_nightly(conn, now_utc, user_id))
    hub.publish("items.changed")
    today = to_local(now_utc, settings["time"].timezone).date()
    step("backup", lambda: backup(conn, backups, settings["jobs"].backup_keep, today))
    if supervisor is not None:
        supervisor.request(0, warm=False, reason="nightly")
    if failed:
        raise failed[0]


def follow_old_day_start(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """Repeats left at a day start you changed before they followed it (migration 046) move at once, not at night:
    materialize moves them."""
    if kv_get(conn, DAY_START_MOVED, None, user_id) is None:
        return
    run(conn, "materialize", {}, now_utc=now_utc, actor="job", user_id=user_id, provisional=False)
    hub.publish("items.changed")
    if supervisor is not None:
        supervisor.request(0, reason="day start")


def tick(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    if supervisor is not None and boundary_passed(conn, now_utc, user_id):
        supervisor.request(0, reason="tick")


def every_minute(last: int | None, now_utc: int, settings: dict[str, Any]) -> bool:
    return last is None or now_utc - last >= 1


def config(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    written = apply_config(conn, now_utc, config_path(), user_id)
    if written:
        hub.publish("items.changed")
        # as the same setting changed in the app (23 Dec, the audit: the plan stayed the old settings', "Replanning"
        # showing, until the next block began)
        if supervisor is not None and not VIEW_ONLY.issuperset(written):
            supervisor.request(settings["planner"].debounce_s, reason="config")


def read_shows(conn: sqlite3.Connection, user_id: int) -> tuple[Any, ...]:
    """What the page shows of the reads beside what they brought: each source's trouble, and the banners."""
    sources = conn.execute(
        "SELECT id, enabled, last_error FROM sources WHERE user_id = ? ORDER BY id", [user_id]
    ).fetchall()
    return [tuple(s) for s in sources], kv_get(conn, "server_problems", {}, user_id)


# `fridayd demo` puts the sample term's Google, Gmail and AI here; empty, the sync reads the real ones.
SAMPLE_APIS: dict[str, Any] = {}


def sync_sources(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    asked, before = kv_get(conn, "sync_now", None, user_id) is not None, read_shows(conn, user_id)
    made = sync(conn, now_utc, user_id, folder=backups.parent, **SAMPLE_APIS)
    if made:
        log.info("sync: %d suggestions", made)
    made += decide_again(conn, now_utc, user_id)  # a link's assignments whose descriptions say another size now
    away = [(c, mac, False) for c, mac in gone_calendars(conn, user_id)]  # gone from its account: no longer read
    back = [(c, mac, True) for c, mac in returned_calendars(conn, user_id)]  # and back in it: read again
    for calendar, mac, on in [*away, *back]:  # said in the history
        run(conn, "calendar_set", {"id": calendar, "mac": mac, "on": on}, now_utc=now_utc, actor="job",
            user_id=user_id, provisional=False)  # fmt: skip
        made += 1
    set_problem(conn, user_id, "sources", "; ".join(failing_sources(conn, user_id)) or None)
    set_problem(conn, user_id, "google", None if SAMPLE_APIS else google_problem(conn, settings, backups.parent))
    if made:
        hub.publish("items.changed")
        if supervisor is not None:
            supervisor.request(settings["planner"].debounce_s, reason="sync")
    # Read as you asked with nothing new, or failed: the page says when, or why (23 Dec, the audit: a new link whose
    # first read failed went on saying "Not read yet"). Nothing planned changed.
    elif asked or read_shows(conn, user_id) != before:
        hub.publish("items.changed")


def sync_integrations(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """Todoist and the other integrations (C96): each read when it's due or you asked, then what goes back sent."""
    asked = bool(kv_get(conn, "integrations_now", False, user_id))
    if asked:
        kv_set(conn, "integrations_now", False, user_id)
    before = read_shows(conn, user_id)
    made = integrations.sync_all(conn, settings, now_utc, user_id, asked=asked)
    if made:
        hub.publish("items.changed")
        if supervisor is not None:
            supervisor.request(settings["planner"].debounce_s, reason="integrations")
    elif asked or read_shows(conn, user_id) != before:  # as sync_sources
        hub.publish("items.changed")
    # What was read is in and told; then how much work it is, from its instructions, which may take its time (24 Dec)
    said = read_instructions(conn, now_utc, user_id)
    if decide_again(conn, now_utc, user_id) + said:
        hub.publish("items.changed")
        if supervisor is not None:
            supervisor.request(settings["planner"].debounce_s, reason="integrations")


def google_problem(conn: sqlite3.Connection, settings: dict[str, Any], folder: Path) -> str | None:
    """What Google still has to be asked for, in words. The mail setting is every mailbox's: one read without Google
    (`mailboxes`) needs nothing of it (23 Dec, the audit: an app password's Gmail, iCloud or Outlook working fine had
    "Google isn't connected" on the Plan page for good). Nor does mail whose every Google account you removed (24 Dec,
    the audit: the last one removed, the same was said until "Read my Gmail" was found and switched off)."""
    chosen = conn.execute("SELECT 1 FROM sources WHERE kind = 'gcal' AND enabled = 1").fetchone() is not None
    calendar = settings["gcal"].read or settings["gcal"].publish or chosen
    # with several accounts, any one allowing it will do
    mail = settings["gmail"].enabled and not connected(folder, (GMAIL_SCOPE,)) and not mailboxes()
    boxes = "SELECT json_extract(config, '$.account_removed') FROM sources WHERE kind = 'gmail'"
    removed = [gone for (gone,) in conn.execute(boxes).fetchall()]
    if removed and all(removed) and not connected(folder):
        mail = False
    if (calendar or mail) and not connected(folder):
        return "Google isn't connected: press Connect under Google Calendar in Settings → Integrations"
    if mail:
        return "Gmail isn't allowed yet: press Allow Gmail beside your account under Gmail in Settings → Integrations"
    return None


def publish(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    try:
        publish_plan(conn, now_utc, user_id, backups.parent)
    except Exception as error:
        set_problem(conn, user_id, "publish", unpublished(conn, error, now_utc, user_id))
        raise
    if kv_get(conn, PUBLISH_FAILING, None, user_id) is not None:
        kv_set(conn, PUBLISH_FAILING, None, user_id)
    set_problem(conn, user_id, "publish", None)


PUBLISH_FAILING = "publish_failing"  # since when the plan couldn't be put on Google Calendar


def unpublished(conn: sqlite3.Connection, error: Exception, now_utc: int, user_id: int) -> str | None:
    """Why your plan isn't on Google Calendar, in words, as a change to an event that isn't there yet is said
    (commands/unsent.py); None for what a few minutes may put right, till they've passed (24 Dec, the second audit:
    the first plan made with the Wi-Fi off read "Publishing to Google Calendar failed: Unable to find the server at
    www.googleapis.com"). Google's own words stay in `job_runs`, for Diagnose."""
    since = kv_get(conn, PUBLISH_FAILING, None, user_id)
    if since is None:
        kv_set(conn, PUBLISH_FAILING, since := now_utc, user_id)
    why = kept(error, "Google")
    if passing(error) and not SIGN_IN_GONE.search(why) and now_utc - since < QUIET_MIN:
        return None
    return f"Your latest plan isn't on Google Calendar yet: {why_waiting(why, 'it')}"


def send_event_writes(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """Changes to your events saved back to Google."""
    google = SAMPLE_APIS.get("google")
    write_events(conn, now_utc, user_id, backups.parent, google)  # changes to an account short of the OK wait
    waiting = (
        conn.execute(
            "SELECT 1 FROM event_writes WHERE user_id = ? AND done_utc IS NULL AND error = ?", [user_id, NEEDS_OK]
        ).fetchone()
        is not None
    )
    folder = backups.parent
    short = [] if google is not None else [a for a in accounts(folder) if a not in accounts(folder, (EVENTS_SCOPE,))]
    if waiting and short:
        who = ", ".join(a or "your Google account" for a in short)
        set_problem(
            conn,
            user_id,
            "event_writes",
            f"Saving your changes to Google needs Google's OK again for {who}: press Connect again beside it in "
            "Settings → Integrations",
        )
        return
    said = [*failed_writes(conn, user_id), *waiting_writes(conn, now_utc, user_id)]
    set_problem(conn, user_id, "event_writes", " ".join(said) or None)


def rate_events(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """How much each new event needs attending, for triage's skips."""
    rate_upcoming(conn, now_utc, user_id, SAMPLE_APIS.get("client"))


def decide_meals(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """Meals planned or not, moved and resized from what tracking learns, for those you let Friday decide."""
    if decide(conn, now_utc, user_id):
        hub.publish("items.changed")
        if supervisor is not None:
            supervisor.request(0, reason="meals")


def archive_pointless_work(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """Work that's pointless once late, archived once its due has passed, and said in the Inbox (commands/pointless)."""
    if archive_pointless(conn, now_utc, user_id):
        hub.publish("items.changed")
        if supervisor is not None:
            supervisor.request(0, reason="pointless")


def questions_due(last: int | None, now_utc: int, settings: dict[str, Any]) -> bool:
    return last is None or now_utc - last >= 60


def questions(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    if prepare_questions(conn, now_utc, user_id):
        hub.publish("status.changed")


def clashes(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """Not at the first start (a plan made afresh for each violated rule, while you're setting up, or for every
    sample a test serves): from the next night on."""
    if last_run(conn, "clashes", user_id) is not None and find_clashes(conn, now_utc, user_id):
        hub.publish("status.changed")


def boundary_passed(conn: sqlite3.Connection, now_utc: int, user_id: int) -> bool:
    """A block of the current plan started or ended between the plan's making and now."""
    saved = current_plan(conn, user_id)
    if saved is None:
        return True
    since, now = saved["created_utc"], format_utc(now_utc)
    return (
        one(
            conn,
            "SELECT 1 FROM blocks WHERE plan_id = ? AND ((start_utc > ? AND start_utc <= ?) "
            "OR (end_utc > ? AND end_utc <= ?)) LIMIT 1",
            [saved["id"], since, now, since, now],
        )
        is not None
    )


def backup(conn: sqlite3.Connection, folder: Path, keep: int, today: date) -> Path:
    """An online SQLite backup, one per day, keeping the newest `keep`. It's a day's backup once it's whole: a full
    disk left an empty file by that name, which read as the day's and pushed a good one out (24 Dec, the second
    audit); those there from before are cleared."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"friday-{today.isoformat()}.db"
    unfinished = [*folder.glob("friday-*.db.part*"), *(f for f in folder.glob("friday-*.db") if not f.stat().st_size)]
    for left in unfinished:
        left.unlink()
    part = target.with_name(f"{target.name}.part")
    try:
        copy = sqlite3.connect(part)
        try:
            conn.backup(copy)
        finally:
            copy.close()
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    for old in sorted(folder.glob("friday-*.db"))[: -max(1, keep)]:  # today's always: `[:-0]` removed none
        old.unlink()
    return target


def look_for_updates(
    conn: sqlite3.Connection,
    now_utc: int,
    settings: dict[str, Any],
    hub: Hub,
    supervisor: Supervisor | None,
    backups: Path,
    user_id: int,
) -> None:
    """A downloaded Friday looks for a newer version at launch and once a day (commands/updates.py, H208);
    checked every minute, it reaches the site only then."""
    if updates.due(conn, now_utc, user_id):
        updates.check_due(conn, now_utc, user_id)
        hub.publish("updates.changed")
