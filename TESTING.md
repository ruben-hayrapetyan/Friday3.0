# Testing Friday

Nothing should be able to break without the tests saying so, several times over. Every feature is tested in three
layers, in depth, and against a stream of generated situations. This file says what each layer is, where its tests
live, how to run them, and what every bug fix and new feature has to add. `tests/test_features.py` checks the parts
of it a machine can check.

**The order is always the same: tests first, then the code, then the tests.** A new feature, a change to how something
works, a bug fix, a fix to a script or to the release tooling: the tests that say what it should do are written before
the code, run, and seen to fail for the reason they were written; then the code is written; then those tests, the
layers they touch and the whole suite are run green. A test written after its code is checked the same way, by taking
the code away and watching it fail. (The owner, 16 Dec 2026: "first tests then build code then test".)

Some runs below need machines an outside contributor won't have. "debian" is the owner's own Linux server, where he
sends heavy runs with his `remote-run` script: where this file says "on debian", run the same command on your own
computer (it's slower). "The Mac half" of the release check is what needs a Mac: the Mac app's tests, and the iPhone
app's, which also need Xcode, an iOS simulator and xcodegen. The tests through real iCloud need the owner's signing
profiles (`Mac/provision.sh`), so only he runs them. A pull request's checks (`.github/workflows/checks.yml`) run the
Python, headless, site and website tests on GitHub's Linux machines.

Friday for Linux is built and tried on Linux with podman: `tests/linux/all.sh` builds it, packs its .deb and .rpm, then
side by side runs it on five fresh systems (`fresh-systems.sh`), as a person's own service through its updates, a version
that doesn't start and its removal (`systemd.sh`), its real window on a made-up desktop (`window.sh`), and the packages
installed, used and taken off on Ubuntu, Debian, Fedora and openSUSE (`packages.sh`). It says which part failed on its last line;
`scripts/prepare-release.sh` runs it for every version. What these can't show, a real desktop's own top bar, its asking
for keys, and Ubuntu's rule for apps like it, is looked at on real ones before a change to them goes out.

## The layers

| Layer | What it proves | Where | Run |
|---|---|---|---|
| Regular | The code does what it says, case by case: commands, the planner, the words Friday says | `tests/` (Python), `web/src/**/*.test.ts(x)` | `uv run pytest`, `pnpm --dir web test` |
| Headless | The whole pipeline: a command sent over HTTP to a real `fridayd`, the plan made, every view read back the same way | `tests/system/` | `uv run pytest tests/system` |
| Web | What you see: a real Chrome, headless, drives Friday's pages and checks what they show | `web/e2e/<feature>.e2e.mjs`, `web/scripts/*-check.mjs` | `node web/e2e/run.mjs`, `node web/scripts/agreement-check.mjs`, `node web/scripts/overflow-check.mjs` |
| Depth | The tests notice a wrong change: each line changed on purpose (a mutation) must fail a test | `scripts/mutation.sh` | `scripts/mutation.sh [module] [tests]` on debian |
| Generated | Thousands of made-up weeks, settings and changes, every plan checked against what must always hold, and against the last release's plans | `tests/stress/` | `uv run python -m tests.stress.run --out DIR` |
| Crowd | Simulated people living in Friday through every command, with its jobs and its races; each fault cut to its fewest steps and kept as a story | `tests/stress/crowd.py`, `tests/test_crowd.py` | `uv run python -m tests.stress.crowd --people 0-399 --out DIR` |

`tests/features.toml` lists every feature with the commands and queries it runs and the pages it's on. Every command
and query belongs to one feature; every one is named in a regular test and a headless test; every feature with a page
has a web test. `tests/features_todo.txt` lists what isn't there yet, while the suite is being built: it only shrinks,
and `tests/test_features.py` fails if something is missing from it or listed but already done.

The planner's search is written twice: in Python for numba (`src/friday/engine/`: kernel, moves, remake, chain, least),
which Friday plans with, and in Rust (`search/`), for a browser or a phone, where numba can't run. They must make the
same plan to the minute: `tests/engine/test_rust_search.py` runs the two side by side, from the random numbers up to
whole made-up weeks, and a change to one needs the same change in the other. It builds the Rust itself and needs only
`cargo` (without it, it's skipped, unless `FRIDAY_SEARCH_BUILT` names a library built elsewhere);
`uv run python -m tests.bench.same_search 0 100000` compares as many weeks as you like, about a second of one core each.
With `FRIDAY_SEARCH_LIB` naming a library, Friday itself plans by the Rust one: that's how to run any other test on it.

The iPhone link (C145) is tested on both sides of iCloud: the server's in `tests/commands/test_phone_link.py` and
`tests/system/test_phone_link_pipeline.py`, the stand-in for iCloud in `tests/phone/`, the Mac app's link in
`Mac/Tests/main.swift` (`Mac/test.sh`), and the three together in `tests/system/test_phone_link_e2e.py`, which builds
the link from the app's own Swift: it needs the Mac, so it runs in the release check's Mac half (debian skips it).
The iPhone app (iPhone/) has three layers of its own: its logic (words, the snapshot it reads, the changes it shows at
once and sends) in `iPhone/test.sh`, run on the Mac against a real snapshot kept in the server's shape
(`tests/phone/test_fixture.py`); its screens in `iPhone/UITests`, driven in the simulator by
`tests/system/test_iphone_app.py` against the web screen tests' Friday (Alex's Thursday at 2pm, `tests/phone/demo.py
--screen`) through the stand-in and the Mac's link, which then checks the Mac made each change once; and a look at
its screenshots (SHOTS=folder). Both need the Mac (the simulator: Xcode, an iOS runtime, xcodegen): the Mac half.
Its pages behind the eye (Projects, Rules, Insights, Settings) are web/'s, built by `iPhone/pages.sh`: their tests are the
web's, and `web/src/app/Pages.screen.test.tsx` draws them as the app does; what they may send is held to their source by
`tests/phone/pages.py`; what the app keeps and asks is in `iPhone/test.sh`; and `FridayPhonePagesTests` opens each in the
simulator.
Through your real iCloud (step 3), `tests/system/test_iphone_icloud.py`: the zone's contract (the one the stand-in
holds, `--contract` in the e2e test) against CloudKit, and the phone in the simulator "Friday iPhone tests" (signed
into your Apple ID) linked to a demo Friday by the Mac's link signed as Friday Test (`Mac/tools/PhoneLinkRound/
PhoneLinkApp.sh`), each in a zone of its own in CloudKit's Development environment, deleted after; and that
CloudKit's Production side takes every record type and field the link uses, checked in a zone of its own there,
deleted after. It uses your iCloud, so it runs only with FRIDAY_ICLOUD_TESTS=1 (and Mac/provision.sh's profiles):
the release check's Mac half.
It never touches your Friday or opens Friday Test.
What the phone draws and lists is decided by the Mac's own rules, held on both sides to shared files: the paints
(tests/phone/paints.json: src/friday/core/paints.py, the web's LookProvider and look.ts, the phone's Shade), and To-do's
groupings and sorts (tests/phone/todo_views.json: written from the web's groups.ts and dueSoon.ts with
UPDATE_PHONE_VIEWS=1, checked by web/src/todo/phoneViews.agreement.test.ts and iPhone/Tests/main.swift). Change a rule
on one side and a test fails until the file and the other side agree. The screen tests' second run
(FridayPhoneDidTests) times two things with a sitting and a meal in their hours, and checks none is drawn under another.

## Fixing a bug

1. Reproduce it first, the way it happened: on a scratch Friday (a test, or `fridayd demo --case alex --ready`), never
   the real one. If it was seen on a page, reproduce it on that page in Chrome (`web/scripts/browser.mjs`).
2. Write the test that fails because of it, in the layer it was seen in:
   - seen on a page: a web test (`web/e2e/`, or a screen test in `web/src` if Chrome isn't needed);
   - wrong data or a wrong answer: a headless test in `tests/system/` through the real server;
   - and always a regular test at the code that was wrong, as close to it as you can get.
3. Check each new test fails without the fix: restore the old file from git by copy (never stash), run, put it back.
4. Fix it, with one plain idea, not a patch for the symptom.
5. Ask what else could break the same way, and test that too:
   - the same fact said in other places (the agreement check, `web/scripts/agreement-check.mjs`, has a check for it);
   - the same kind of plan in other situations: add what must always hold to `tests/stress/harness.py`
     (`plan_issues`) or a scenario to `tests/stress/scenarios.py`.
6. Run the layers it touches, then the whole suite (heavy runs on debian: `remote-run`), then the mutation run of the
   module you changed: no new surviving mutants.
7. Write the test's comment with the date and what happened ("23 Nov, a user: …"), so the next reader knows why it's there.

## Adding a feature or changing how something works

1. Say what it should do, as the person using it would see it, and write that down as tests before any code:
   - a regular test at each function or command it adds or changes, cases at the edges included (empty, the most
     there can be, the oldest and newest data it will meet);
   - a headless test sending each new or changed command and query over HTTP to a real `fridayd`;
   - a web test (or a screen test in `web/src`) driving each page it shows on; for the phone, its logic tests
     (`iPhone/test.sh`) and a screen test;
   - for scripts and release tooling, a test that runs the script's own checks on a scratch copy.
2. Run them and watch each one fail, for the reason it was written (not an import error or a typo in the test).
3. Add it to `tests/features.toml`: its commands and queries and its pages. Nothing goes on
   `tests/features_todo.txt` for a new feature.
4. Write the code, with one plain idea.
5. Run the new tests green, then the layers it touches, then the whole suite (heavy runs on debian: `remote-run`),
   then the mutation run of the module: no new surviving mutants.
6. A change to what's already there also says what must keep working: the tests of the old behavior that still
   holds stay, and the ones it changes are rewritten first, in step 1, never loosened afterwards to let the code
   pass.
- Words Friday says about the plan are checked against the plan: a new number or sentence gets a check in
  `web/scripts/agreement-check.mjs`.

## Any hour of the day

The server tests run against the real clock. A test that sets something up "today" can hold only by daylight (24 Nov:
the meals test made a 5-7pm Dinner and failed when run after 7pm, since a repeat made after its time rightly isn't
backfilled). `FRIDAY_TEST_HOUR=H` runs the server tests in a zone where it's H o'clock now; before a release, run
`tests/system` at 23, 3, 4 (the day's start), 7 and 19 (on debian, it's heavy). A test that needs a time of day says so
itself (`TZ = zone_for_hour(12)`), not by when it happens to run.

The web tests write Friday's local times from their own clock, so that clock reads Friday's zone, not the machine's
(25 Nov: on a Mac in Chicago a snack begun "20 minutes ago" ate 80): the screen tests run in Alex's zone
(`SCREEN_ZONE`, web/src/test/server.ts), and the browser tests' Node in the sample's (web/e2e/run.mjs). Chrome keeps
the machine's zone: the page follows Friday's clock itself.

They run at one hour of Friday's day too: the screen tests at Alex's Thursday 2pm (`SCREEN_HOUR`), the browser tests at
2pm on this week's Tuesday (Alex's term is laid out around the week: on a Friday its events and mail were past),
the sample's server shifted there and Node's clock with it (`FRIDAY_TEST_HOUR=H` for another hour; not
with `--url`, which tests the Friday given as it is). Run past midnight, Friday's day is still yesterday's until 4am,
and every "yesterday" and "3 days back" in the browser tests was a day off (26 Nov). A test that needs free time sets it
up where the calendar has it (decisions.e2e.mjs finds two free hours tomorrow), not in the next hours, whatever they hold.

## What "in depth" means

Line coverage only says a line ran. A mutation run changes the code on purpose, one small change at a time (a `<`
made `<=`, a branch taken away, a number off by one), and runs the tests: each change has to fail at least one test.
A change that no test notices (a surviving mutant) is a missing test, and is written before the work counts as done.
The first run, on the pro tips (24 Nov), let 65 of 341 changes through its 15 passing tests: coverage alone said 100%.

Coverage itself: `scripts/coverage.sh` (Python and the web app). The planner's inner loops are compiled (numba), so
the coverage tool can't see them run: measure with `NUMBA_DISABLE_JIT=1` to count them.

## Generated situations

`tests/stress/` makes worlds: people from `friday.sim.profiles` and generated ones, with random settings (sleep, day
start, paces, rules, breaks, time zones including half-hour ones and daylight-saving nights), random schedules and
random changes (add, edit, finish, skip, pin, lock, wait for, undo). After each change every plan is checked for what
must always hold (no overlaps, no work over events, sleep and meals kept, nothing past a hard due unless it's said
late, waits in order, locks kept, the pages' words agreeing with the plan). The same worlds also run on the last
release, and the plans are compared: a difference no change explains is flagged.

### A crowd of simulated people

`tests/stress/crowd.py` lives whole lives in Friday: each person has habits (some track sleep or meals, some never
answer the Review, some go away for a week) and makes steps from every command Friday has, with time passing, its own
nightly jobs run, and sometimes a change landing while it plans. After each step: nothing crashed, a refusal changed
nothing, undo gives back exactly what was there, a plain to-do can still be added, a plan comes out and holds, every page
answers, and nothing called another computer. The same number is the same person, living the same life each time.

    PYTHONPATH=src:. uv run python -m tests.stress.crowd --people 0-399 --steps 80 --out DIR --jobs 6   # on debian
    PYTHONPATH=src:. uv run python -m tests.stress.crowd --story tests/stress/stories/NAME.json

A fault is cut down to the fewest steps that still cause it and written as a story. Once fixed, the story goes to
`tests/stress/stories/` under a name that says what happened, and `tests/test_crowd.py` lives it (and a few people) in
every check. Run a few hundred people before each release; a new command must be in some life (`tests/stress/steps.py`
makes its input) or in `LEFT_OUT` there with the reason.

### Several devices of one person

`tests/devices/` has two or more Fridays of one person, apart and in step again, with letters passed by hand
(`tests/devices/devices.py`) or through a real postbox. Three of its tests are random histories: any changes on each
device (`test_in_step.py`), a calendar one of them reads (`test_calendars.py`), and a second computer that joins with a
week of its own, both on one Google account, where things change too (`test_second_computer.py`). The same number is the
same history. A dozen of each run in every check; before a release, on debian, hundreds:

    FRIDAY_MANY_DEVICES=300 uv run pytest tests/devices
    FRIDAY_TWO_DEVICES=1 uv run pytest tests/commands tests/sync   # each test again, on a laptop with a phone in step

In a real Chrome, on the page that needs no server (`pnpm --dir web exec vite build --mode page`), served as it would be
online with its postbox (`friday/devices/online.py`): `node web/e2e/in-page.mjs` (one page: offline, a second tab, a newer version), `node web/e2e/in-step.mjs` (a
laptop, a phone and a tablet join and stay in step), and `node web/e2e/computers.mjs` (two computers with a server each,
and a phone).

Those are Chrome. Every browser on an iPhone or iPad is Safari's engine, so `FRIDAY_WALK=page uv run pytest tests/walk`
opens the same page in WebKit: a week planned, kept, opened again with no internet, and two phones in step.

### How long a plan may search in a test

Tests of what must hold in any plan search briefly (`QUICK_ENGINE`, tests/commands/helpers.py), and every Python test
stops an overloaded week's search after a set amount of work, not some seconds (`FRIDAY_FIXED_EFFORT`, tests/conftest.py),
so a busy computer changes nothing. Before a release the same tests also run with `FRIDAY_FULL_PLANS=1`: people's weeks
planned on the budget their own Friday has. A test never asserts that something took under so many seconds unless what
it guards against takes many times longer; check the fact instead (what was cancelled, what the server's log says).
