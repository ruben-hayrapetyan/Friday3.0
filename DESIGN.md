# Friday — Design Document

Version 3 · first written Oct 18, 2026 · kept current as of December 2026

This is the specification for Friday. It began as the plan for a build from scratch and is kept up to date as Friday changes: where it and the code disagree, the code is right and this document is the one to fix. Its scheduler is an energy sampler with walls (sections 10–11), chosen by a research program that compared it with a staged CP-SAT engine on one shared evaluator; its learning layer (section 21) comes from the same research. Section 23 is an outline. Where this document gives a number (a weight, a threshold, a time limit), it is a starting value to verify, not a fact.

---

## 0. Purpose, scope and principles

Friday is a calendar and to-do app that decides **when** you do things. You tell it what needs doing (or it reads it from your course feeds). It keeps a detailed plan for the next two weeks and a rough one for the months after, tells you what to do right now, lets you do something else whenever that is safe, and replans as life happens.

The goal: you never think about when to do things; you trust the plan; it lets you be flexible; and it learns how you work.

### Principles (these hold in every milestone)

1. **Deterministic planning.** The same snapshot, settings version, learned-profile version and seed give the same plan. The scheduler is randomized search, but its randomness is seeded and its budget is counted in steps, not seconds (11.9). No LLM decides the plan.
2. **Deadlines first, guaranteed by walls.** Hard rules (one thing per slot, locks, windows, caps, chunk limits, dependencies, and on-time hard deadlines) are walls the search never crosses, not weights it trades. A hard item that is on time in the start plan is never made late. Then wellbeing, then preferences, as the stage policy defines (11.8).
3. **Never infeasible.** Work that does not fit goes to overflow and is priced. Overload becomes a triage decision, never an error.
4. **Exact explanations.** Every cost the engine optimizes can be recomputed from a solution, to the integer.
5. **Convex penalties only.** Every rule is a slot price, a ban, or a linear quantity with a hinge curve whose slopes are non-negative. Every rule is compiled into the kernel and must match the evaluator exactly (11.5).
6. **The plan is a budget, not a script.** The only thing that must hold is that deadlines stay feasible. Everything else bends around what you actually do.
7. **No agent inside Friday.** An LLM never plans and never changes anything on its own: it only proposes, and you confirm. It may (a) extract items from documents into a review inbox (mail and documents by `llm.model`; calendar entries' kinds and titles sorted by the smaller `llm.small_model`, M13); (b) read a quick-add line the grammar cannot parse into fields you confirm (`ask_ai`); (c) turn a request in your own words, or a rule the Rules page's grammar can't read, into Friday's own commands that you apply one at a time or all at once (`ask_claude`); and (d) rate how much each upcoming event needs attending, so triage can offer one to skip (`commands/rating.py`). Agents drive Friday from outside, through the same commands as everything else.
8. **One command vocabulary.** Every interface is generated from one registry. Every command supports preview and undo and records who issued it.
9. **Mechanism in code, policy in settings.** No personal preference is hard-coded. Settings are data; the personal build may also load Python rule plugins.
10. **Readable code** (section 4.4). You will edit this code by hand.
11. **Personal first, hosted-ready.** Build for one user, but keep the seams in section 23 so a hosted service is possible later.
12. **Nothing external changes the schedule unreviewed.**

### Non-goals

An in-app agent; editing through Google Calendar; multi-user features beyond the seams; locations and travel time in the engine (beyond fixed minutes kept around events you name, a `travel` rule); scheduling with other people. Friday's clients, the iPhone app among them, are in section 3.6.

---

## 1. Concepts and glossary

| Term | Meaning |
| --- | --- |
| Item | Anything Friday knows about: a class, a problem set, a project, a meal, a store run. Its behavior comes from its facets (section 6) |
| Facet | One independent property of an item: when, amount, shape, firmness, value, relations, context, certainty |
| Preset | A named set of facet defaults (Assignment, Class, Errand, …). You pick a preset; you never have to pick facets |
| Area | An optional group with a color: CS 1110, CS Club, FinCity, Health. Rules can target areas |
| Tag | A free-form label (`+reading`). Rules can target tags |
| Series | A repeat rule that creates items (occurrences): every class meeting, a daily shower, gym 3 times a week |
| Occurrence | One item created by a series |
| Fixed item | An item at a set time (class, appointment, shove). Friday schedules around it |
| Flexible item | An item Friday places (work, errands, meals within a window) |
| Unit | 15 minutes; the unit of all durations in the engine |
| Slot | One cell of the scheduler's grid: 15 minutes in the fine zone, 30 minutes in the coarse zone |
| Planning day | From `day_start` (4am) to the next day's 4am, so 1am work counts as the night before. The calendar draws by date: 1am is under the next date's column, and work over midnight is two pieces (15 Nov) |
| Horizon | The scheduler's detailed window (default 14 planning days from now). The allocator looks further (default 12 weeks) |
| Block | One run of consecutive slots of one item in a plan. Its key is `item_id@start` and is stable across plans |
| Plan | All blocks from one scheduler run. One plan is current. A **provisional** plan is the executor's instant preview |
| Pin | Your instruction that an item happens at a given time: **preferred** (resists moving, may move) or **locked** (cannot move). Pins belong to items, not to plans |
| Stage | `deadlines`, `wellbeing` or `preferences`: the three parts of a plan's cost, in priority order |
| Energy | A plan's cost as the sampler sees it: the stage values combined by stage weights (11.5) |
| Wall | A hard rule enforced by never making a move that breaks it (11.4) |
| Protected item | A hard-deadline item that is complete and on time in the start plan; walls keep it on time |
| Chain | One independent run of the annealing sampler; several run in parallel and the best wins |
| Step budget | How many moves a chain proposes; fixed per problem size so plans are deterministic |
| Learned multiplier | A per-rule factor on the hand-set weight, learned from your comparisons and drags (section 21) |
| Rule | A configured use of a rule type, with a name, weight, stage, scope and parameters |
| Points | The unit of every penalty. Anchor: 1 point = moving 1 hour of already-planned work |
| Overflow | Work that does not fit in the horizon; priced, reported, never an error |
| Quota | The allocator's minimum for an item in one week of the horizon |
| Pacing line | The progress an item should have made by a given date (linear by default) |
| Slack | How long an item with a hard deadline can wait before deadlines become infeasible: its latest start minus now |
| Safe swap | Something you could do now instead of the planned item without making any hard deadline infeasible |
| Reserve | Free time the plan deliberately leaves open (e.g. 2 h on weekday evenings) for spontaneous things |
| Open item | An item with no fixed amount that fills free time, with each extra hour in a day worth less than the one before (a book, a side project) |
| Dial | One of four numbers that scale your settings for a day: capacity, rest, spread, growth (section 17.6) |
| Pace | A saved set of dial values with a name: Normal (the default), Easy, Push, or your own. Switching pace can last a set time, after which Friday returns to the default. Unrelated to pacing lines |
| Shove | Clearing time for yourself: a fixed item of kind `shove` |
| Tentative | An item placed in a gap without committing to a time ("store run sometime this weekend"). It never anchors the plan |
| Progress | Recorded work on an item: from the timer, the review, a slider, a retroactive log, or an assumption |
| Review | The check of what actually happened, asked in the Inbox task by task, only where Friday doesn't know (section 8) |
| Command | One action in Friday's vocabulary: `add`, `done`, `pin`, `shove`, … (section 9) |
| Actor | Who issued a command: `you` (the web and Mac apps), `cli`, `job`, `config` (`friday.toml`), `phone` (the iPhone app), `sync:<source>` (a trusted calendar or a connected app), or `mcp:<name>` (an assistant's token) |

---

## 2. A day with Friday

- **Morning.** Friday's first look of the day opens with the brief, today's three big rocks: *PS5 (2 h, due Wed), Project draft (1.5 h, on track), Laundry.* Now shows *PS5, 10am–12pm*, with two safe swaps underneath.
- **10:20am.** You type `reading ch 4 #psych due fri ~1h` into quick-add. Chips appear as you type. Enter: the item appears in To-do under This week. A ghost shows where it will probably land, and two seconds later the solver confirms it.
- **11am.** You'd rather do the reading now. You tap it in Now's safe swaps; the timer starts; at the next replan PS5 moves to the afternoon.
- **3pm.** Friends invite you out. You select 3pm–7pm and press Shove. Friday says that nothing becomes late, and the new plan moves PS5 to 8pm–10pm.
- **Evening.** The Inbox's count shows the day's review, only what Friday can't account for (the reading was timed): PS5 about half done, laundry not done. Friday asks nothing else.
- **Night.** The allocator notices the project is behind its pacing line and raises its quota for this week. Tomorrow's plan reflects it.
- **Next Monday.** You wake up sick. `friday pace easy --for 5d`. Friday previews the change (book writing paused, hard work spread evenly, heaviest day 4.5 h, every deadline still met) and you apply it. On Saturday it goes back to Normal by itself.

---

## 3. Architecture

### 3.1 Layers

One Python package, `friday`, in layers. A module imports only from its own layer or lower ones. `tests/test_layers.py` parses every module with `ast` and fails on any upward import.

```text
 5  cli/                                   Typer client. Imports only friday.api.
 4  server/                                FastAPI app, SSE, solver worker, placer, job loop, MCP, phone listener.
 3  commands/ estimate/ notify/ ingest/ sync/ integrations/ sim/
                                           Command implementations, estimates, webhooks,
                                           outside world (feeds, mail, Google, connected apps), simulator.
 2  planner/                               The only code that turns database state into engine inputs and back.
 1  engine/  learn/                        Pure: scheduler, allocator, executor, rules, evaluator, explain;
                                           learn/: preference fitting and the supervisor's maths. No db, clock or network.
 0  core/   api/                           Time, items, recurrence, text, quick-add grammar, settings, db.
                                           api/ holds the command schemas (pydantic), shared with the CLI.
```

Extra rules:

1. `engine/` imports only `core/` modules that have no I/O (`time`, `items`, `textnorm`, `pace`), the standard library, pydantic, numpy, numba, scipy and OR-Tools; `learn/` the same core modules, pydantic, numpy and scipy.
2. Within layer 3, `commands/` may import the other layer-3 packages. No other layer-3 package imports another, except that `ingest/` may use `estimate/` and `sync/google_auth`, `sim/` may use `commands/`, and `integrations/` may use `commands/`, `ingest/ics`, `sync/google_auth`, `sync/gmail` and `sync/imap_any`.
3. `cli/` imports only `friday.api`. It talks to the server over HTTP and runs on any machine.
4. Only `planner/`, `commands/` and `server/` write to the database.
5. The web app (`web/`) is a separate TypeScript project. Its only contract with Python is the OpenAPI schema the server generates.

### 3.2 Processes

| Process | What runs there |
| --- | --- |
| `fridayd` (API process) | FastAPI on uvicorn (one worker); command execution; the executor; SSE; a job thread waking every 30 s |
| Solver worker | One child process (`multiprocessing`, spawn) that receives snapshots and returns solutions. Started and supervised by `server/worker.py` |
| Placer | One child process (spawn) that makes the quick placement after a change has answered, keeps it for the plan view and publishes `plan.provisional` (`server/placer.py`) |
| Web app | In development, the Vite dev server proxying `/api` and `/events` to `fridayd`. In production, built files served by `fridayd` |

### 3.3 Flows

1. **A command arrives** (web, Mac or iPhone app, CLI, job or agent). In one transaction, Friday validates it, applies it, writes a `command_log` row (actor, input, result, undo data) and raises the plan generation. On commit it publishes an SSE `items.changed` event.
2. **Instant feedback.** The command answers as soon as it is saved. If it affects the schedule, the placer process then makes a provisional placement in milliseconds (14.6), keeps it for the plan view and publishes `plan.provisional`, and the app redraws the plan with it. A preview, and a command from the CLI, get the placement in the response.
3. **Debounce.** Three seconds after the last schedule-affecting command, the planner takes a snapshot and sends it to the worker. If a newer generation arrives while a solve is running, the worker is stopped (section 15.5) and the newer snapshot is solved instead.
4. **Plan.** The worker runs the allocator, then the scheduler (construct → repair → fallback if needed → anneal), checks the result with the evaluator, and returns it. The planner assembles blocks, costs and the change list, saves the plan as current, and publishes `plan.changed`.
5. **Jobs** (every 30 s, catching up after downtime; `server/jobs.py`): the nightly replan with series materialization, end-of-day assumptions, learning refits and a backup; a warm replan when a block boundary has passed; reading calendars, mail and connected apps; publishing to Google Calendar; applying `friday.toml`; and looking for updates.

### 3.4 When something fails

| Failure | Effect | Recovery |
| --- | --- | --- |
| Server off | Web app shows its last cached plan read-only; CLI exits 2 | Missed jobs run once on start |
| Scheduler result fails the evaluator check (a kernel bug) | Current plan stays; red banner; the snapshot is saved for replay | Logged; fix and replay |
| Worker crashes | Restarted; the snapshot is retried once | Logged; banner if it fails again |
| Invalid settings change | Rejected with the field and reason; old settings stay | Fix and save again |
| Undo of a command whose rows changed since | Refused with the conflicting command named | Undo the later command first, or edit by hand |

### 3.5 Why it is built this way

| Choice | Instead of | Reason |
| --- | --- | --- |
| Three planning layers | One big model | Long horizons, fine timing and instant answers stop competing for one model's solve time |
| Solver in a worker process | Solve inside requests | The API never blocks; stale solves can be cancelled |
| SSE | Polling | Plans appear as soon as they exist; one-way push is all the app needs |
| One command registry | Hand-written routes, CLI and tools | Every interface agrees by construction; agents get exactly what you get |
| Command log with undo data | No history | Undo, audit, "what changed", agent accountability, and training data for learning |
| Settings in the database | A Python file | Editable from the app; versioned; works for a hosted service. Plugins keep code rules for you |
| React + TypeScript | Server-rendered pages | Drag, ghosts, a palette and optimistic updates need client-side state |
| SQLite (WAL) | Postgres | One user, small data, one file. Queries stay portable (section 23) |
| Energy sampler with walls | Staged CP-SAT, or penalties in a Boltzmann machine | ~15× faster plans, deterministic by step budget, every avoidable deadline met; penalties and pure Boltzmann encodings lost the deadline guarantee in research (section 10) |
| An LP for the allocator, CP-SAT for the deadline fallback | Sampling everywhere | Small exact problems where a solver is fast and provably right |

### 3.6 Clients

Every client talks to the same `fridayd` through the same commands; planning happens only there.

| Client | What it is |
| --- | --- |
| Web app (`web/`) | The React app (section 18), served by `fridayd`. The Mac app shows it |
| Mac app (`Mac/`) | How Friday is installed: a macOS app that bundles `fridayd`, its own Python, the web app and the compiled planner (`Mac/build.sh`, `Mac/bundle.sh`), starts the server and shows the web app in a window. It also sends the Mac's calendars and Reminders to the server (`mac_sync`, `reminders_sync`) |
| iPhone app (`iPhone/`) | Friday on your iPhone, linked to the Mac's Friday through a record zone in your own iCloud (`Mac/Sources/LinkZone.swift`). The Mac app saves the `phone_snapshot` query's answer there (one `PhoneSnapshot`: the Mac's own Dock, week, To-do and Inbox, marked `provisional` while a quick placement waits for the solve) and runs what you change on the phone as commands with actor `phone`, which may run only what `registry.PHONE_COMMANDS` lists. It says how the link is going with `phone_link_report`. Planning, rules and settings stay on the Mac |
| Linux app (`Linux/`) | `fridayd` as the person's own systemd service, with the web app in a window of its own (`Linux/window`, Electron): the timer's ring and a menu in the top bar, notifications, keys from any app, `friday://` links, opening at login. Closing the window leaves Friday running; Quit stops the service. Where a Linux can't show the window, Friday opens in the browser (`Linux/friday-open`). `Linux/build.sh` makes the download and `Linux/packages.sh` its .deb and .rpm, which put Friday in each person's own folder on first open; it updates itself there (`Linux/start.sh`, `commands/updates.py`) |
| CLI and assistants | `friday` (section 19) and MCP (22.8), over the same HTTP API |

---

## 4. Repository, dependencies and code style

### 4.1 Layout

```text
friday/
  DESIGN.md  README.md  CONTRIBUTING.md
  docs/research/                  # the research behind the planning engine: its report and engine reference
  pyproject.toml                  # Python package, entry points `friday`, `fridayd`
  src/friday/
    core/
      time.py                     # grid, planning days and weeks, UTC <-> local
      items.py                    # item facets, presets, validation (pure types)
      series.py                   # series -> occurrences (pure)
      recurrence.py               # RRULE expansion, repeat shorthand, describe()
      textnorm.py                 # title normalization
      quickadd.py                 # quick-add grammar -> ParseResult
      dates.py                    # date, time and duration shorthand
      settings.py                 # settings models, defaults, validation
      pace.py                     # dials, paces, and how dials scale settings per day (pure)
      db.py                       # connection, migrations, small query helpers
      presets.py  guess.py        # the built-in presets; a title's kind from its words
      migrations/                 # 001_initial.sql … one numbered file per change
    api/
      commands.py                 # pydantic Input/Output per command
      types.py  views.py          # shared response types (Item, Block, Plan, Now, PhoneSnapshot, ...)
      verbs.py                    # every command and query with its route (written by scripts/make_verbs.py)
    engine/
      problem.py                  # Problem, EngineItem, Solution
      pwl.py                      # Lin, Curve, Measure
      rules/__init__.py           # Rule base, Scope, FORBID, registry
      rules/prices.py             # price and forbid rules
      rules/measures.py           # measure rules
      evaluate.py                 # independent exact evaluator: stage values, per-rule totals
      checker.py                  # every wall violation of a plan
      compile.py                  # Problem + rules -> flat arrays for the kernel
      kernel.py                   # numba: state, incremental energy, walls
      moves.py  chain.py          # the 11 moves; the Metropolis chain over the kernel
      prune.py  waits.py          # pruning (11.2); what waits for what, in topological order
      construct.py                # earliest-deadline construction honoring every wall
      repair.py                   # deadline-stage repair with penalties
      cpsat_deadlines.py          # CP-SAT deadline fallback (11.10)
      sampler.py                  # annealing schedule, stage policy, chains, tabu finish, budgets
      scheduler.py                # the pipeline: construct -> repair -> fallback -> anneal
      allocator.py                # day-level LP, pacing and quotas
      executor.py                 # EDF feasibility, latest starts, slack, safe swaps, provisional placement
      explain.py                  # per-block costs, why, why-not by relocation
    learn/
      preferences.py              # Bradley-Terry fit of learned multipliers, answer noise
      state.py                    # dial-seeded hidden state: inference and the gate (opt-in)
      proposals.py                # missing-rule templates and cross-validated gain
      queries.py                  # which comparisons to ask
      energy.py                   # the learned energy map (21.7)
    planner/
      snapshot.py                 # db state -> Snapshot (frozen, picklable)
      build.py                    # Snapshot -> Problem (grid, pruning, pins, locks, the rules it adds, 12.6)
      inputs.py                   # allocator and executor inputs, over their longer spans
      assemble.py                 # Solution -> blocks, costs, change list, report
      service.py                  # replan, what_if, preview, lock conflicts, provisional
      views.py                    # why, why_not, triage, change lists
      even_cut.py  late_cutoff.py  holds.py  ...   # planner-level rules and the rest of the planner
    commands/
      registry.py                 # @command decorator, context, transaction, log, undo
      items.py  pins.py  progress.py  series.py  shove.py  settings.py  reviews.py  queries.py
      inbox.py  decisions.py  phone_link.py  ...   # one module per area; the full list is api/verbs.py
    estimate/durations.py  size.py  lengths.py   # Friday's lengths, from their size and what you timed, and bias (6.6)
    notify/webhooks.py            # webhooks (22.8); notifications were removed (section 20)
    ingest/                       # ICS feeds, LLM extraction, the calendar sorter, the AI providers (22)
    sync/                         # Google Calendar and Gmail, IMAP mail, Google sign-in
    integrations/                 # connected apps: Todoist, Notion, Asana, Trello, Microsoft, … (22)
    sim/                          # semester generator, simulated user families, metrics
    server/
      app.py                      # FastAPI app; routes generated from the registry
      events.py                   # SSE hub
      worker.py                   # solver worker process and supervision
      placer.py                   # the quick placement after a change, in its own process (3.3)
      jobs.py                     # job loop
      config.py                   # applying friday.toml (22.9)
      mcp.py  phone.py            # MCP server; the phone's listener over Tailscale
      main.py                     # `fridayd` (serve, init, mcp, google-login, …)
    cli/
      main.py                     # Typer app generated from friday.api.verbs
      render.py                   # terminal output
  web/                            # React + TypeScript (section 18)
  Mac/  iPhone/                   # the Mac app and the iPhone app (3.6)
  tests/                          # one folder per layer, plus test_layers.py, scenarios/, bench/
```

### 4.2 Dependencies

**Python 3.12+, managed with `uv`:**

| Package | Used by | Purpose |
| --- | --- | --- |
| numpy, numba | engine | the compiled scheduling kernel |
| scipy | engine, learn | the allocator's linear program (HiGHS), fitting the preference model |
| ortools | tests | CP-SAT, a second opinion on the least lateness (11.10); not shipped since 25 Dec |
| pydantic (v2) | core, api, server | settings, command schemas, validation |
| python-dateutil | core | RRULE |
| fastapi, uvicorn | server | HTTP, OpenAPI |
| typer, httpx, rich | cli | commands, HTTP client, output |
| tomli-w | core | writing settings as TOML (reading uses stdlib `tomllib`) |
| icalendar, anthropic, google-auth-oauthlib, google-api-python-client, mcp | ingest, sync, integrations, server | the outside world (M10, section 22) |
| segno | commands | the QR code a phone scans to pair (Settings → Phone; approved 8 Nov, C61) |
| pytest, pytest-xdist, hypothesis, ruff, selenium, playwright | dev | tests, property tests, lint, browser tests (`tests/walk/`) |

Anything else needs approval.

**Web, managed with `pnpm`:** React, TypeScript, Vite, TanStack Query, React Router, Tailwind CSS with Radix primitives (shadcn/ui), `openapi-typescript` for the generated client types, `vite-plugin-pwa`, Vitest with Testing Library and happy-dom, and three.js for the walk-through's 3D town (`web/src/dialogs/walk/`). There is no calendar library: the grid is our own component (section 18.4). There is no global state library unless one is clearly needed; React state and TanStack Query come first.

### 4.3 Where to change what

| To change… | Edit |
| --- | --- |
| A preference, weight, sleep time, preset, threshold | Settings in the app, `friday settings-set KEY VALUE`, or `friday.toml` (22.9) |
| How hard Friday pushes you right now | The dials, or switch pace: `friday pace …` (section 17.6) |
| A rule only you need | A Python plugin in `~/.config/friday/rules/` (section 17.4) |
| How a built-in rule computes | `engine/rules/prices.py` or `measures.py` |
| What a command does | its function in `commands/` |
| What quick-add understands | `core/quickadd.py` |
| What a screen shows | its component in `web/src/` |

### 4.4 Code style

This code will be read and edited by hand. Optimize for a reader who knows Python and TypeScript but did not write the code.

- **Names do the explaining.** `remaining_minutes`, `latest_start`, `is_safe_swap`, not `rm`, `ls`, `chk`. Functions are verbs, values are nouns.
- **Short functions with one job.** If a function needs a comment to separate its parts, split it.
- **Visible data flow.** Plain functions and dataclasses. Pass what a function needs, and return what it produces. No hidden state, clever metaprogramming, or inheritance trees. The only registries are rule types and commands.
- **Type hints everywhere** in Python, and `strict` TypeScript.
- **Comments only for why.** Plain sentences, the way you'd explain it to a friend. Never restate the code. No banners, emoji, or "This function…" openers. A docstring is one line, and only when the name isn't enough.

  ```python
  # Bad
  # This function calculates the remaining minutes for the item by subtracting progress.
  def remaining(item, progress): ...


  # Good
  def remaining_minutes(item: Item, progress: list[Progress]) -> int:
      # Timer sessions replace the planned block they overlap, so don't count both.
      ...
  ```

- **Files under ~400 lines.** Split by responsibility, not by layer of abstraction.
- **Tests read as examples.** A test name says the behavior (`test_rest_day_is_used_when_it_is_the_only_time_before_the_deadline`).
- **No dead flexibility.** No options nobody uses, and no interfaces with one implementation.

---

## 5. Time model

All timezone logic lives in `core/time.py`.

- **Storage.** Timestamps are UTC ISO strings ending in `Z`, to the minute. Series start times and per-occurrence edits are stored in local time, so repeats keep their wall-clock time across daylight-saving changes. The API speaks local `YYYY-MM-DDTHH:MM` and converts at the edge.
- **Units.** A unit is 15 minutes. Flexible durations are whole units, with input rounded up (`40m` → 3 units). Fixed items are exact to the minute.
- **Planning day and week.** Day from `day_start` (default 04:00) to the next 04:00; week from `day_start` on `week_start` (default Monday). A slot belongs to the planning day containing its start, so a daylight-saving change at 02:00 falls in the previous date's planning day.
- **The scheduler grid.** It starts at now, rounded up to the next unit boundary, and covers planning days 0 … H−1 (`horizon_days`, default 14).
  - Days 0 … F−1 (`fine_days`, default 7) use 15-minute slots.
  - Days F … H−1 use 30-minute slots; the zone boundary is at `day_start`.
  - Slots are stepped in UTC, and every slot has `index`, `start_utc`, `end_utc`, `units` (1 or 2), `day`, `weekday`, `local_minute` and `week`. Index S is the overflow slot.
  - A daylight-saving day has 4 more or 4 fewer fine slots. A zone whose offset is not a multiple of 15 minutes is rejected.
- **The allocator grid** is one bucket per planning day, from day 0 to `allocator_weeks` × 7 (default 12 weeks).
- **Helpers:** `to_utc(local)` (a local time inside a DST gap moves forward; an ambiguous one takes the first occurrence), `planning_date(utc)`, and `night_utc(date)` / `wake_utc(date)` (that night's bedtime and wake as UTC).

`fine_days`, the slot lengths and `horizon_days` are settings. Daylight-saving days must be handled (they were simplified away in the research), and the kernel must be tested on them.

---

## 6. Items

### 6.1 Facets

Every item has all eight facets. Most have defaults, so a typical item sets two or three.

| Facet | Field(s) | Options | Notes |
| --- | --- | --- | --- |
| When | `when` | `fixed` · `window` · `anytime` | `fixed`: `start_utc`, `end_utc` exact. `window`: `release_utc` (null = now) and `due_utc` (null = no deadline). `anytime`: neither |
| Amount | `amount` | `fixed` · `elastic` · `target` · `open` | `fixed`: `duration_units`. `elastic`: `min_units`, `ideal_units`, `max_units`. `target`: `target_units` and `cap_units` (default ⌈1.5 × target⌉) inside the window. `open`: no amount; `daily_ceiling_units` (default 4 = 1 h; at 3 h a book took every free afternoon, M15) caps it per day. Open items fill free time, never overflow and are never late (section 12.2, `open_value`) |
| Shape | `shape`, `min_chunk_units`, `max_chunk_units`, `chunk_cost` | `one_sitting` · `split` | `split` items may have a minimum chunk (default 2 units = 30 min) and a maximum. `chunk_cost` (0 … 1, default from the preset) is the size-proportional cost of each extra chunk: with 0.1, each extra chunk of a 4-hour item costs 0.4 × the `chunk_cost` rule's weight in points. Spreading work across days, or keeping it to few, is a rule that names the work (`spread`, `cluster`, 12.2), not a facet (14 Nov) |
| Firmness | `firmness`, `importance` | `hard` · `soft` · `none`; importance 1–5 | `hard` deadlines are settled in the deadlines stage, guarded by walls (11.4) and watched by the executor. `soft` lateness is a preference. `none` means the due date is only a pacing target |
| Value | `neglect_carry` | 0 … 1 | Targets only: the share of last window's shortfall added to this window's target (default 0.5) |
| Relations | `parent_id`; `dependencies` table | — | Projects are trees. A dependency says B may only start once a fraction of A is done, after a lag (section 6.4) |
| Context | `energy`, `location` | energy `deep` · `light` · `physical` · `social` · null; location text | Energy drives deep-run limits and energy prices. Location is stored but not used by the engine yet |
| Certainty | `certainty` | `planned` · `tentative` | `tentative`: placed in a real gap inside its window, never anchors the plan, never counted as moved; made real by `start` |

Fixed items also have `event_kind` (class, meeting, exam, shove, other → buffers from settings) and `blocks_time` (0 = shown but schedulable over).

### 6.2 Presets

Presets live in settings as data: name → facet defaults. You can edit them and add your own. The built-in set:

| Preset | When | Amount | Shape | Firmness | Energy | Other |
| --- | --- | --- | --- | --- | --- | --- |
| Task | window | fixed | one sitting | hard | null | a to-do whose title says nothing more ("Book dentist"); 30 min (C97) |
| Work task | window | fixed | split, min 30 min | hard | deep | from a work tracker (Asana, Jira, Linear, GitHub, Trello, Notion); 1 h |
| Assignment | window | fixed | split, min 30 min | hard | deep | importance 3 |
| Project | window | fixed | split, min 60 min | hard | deep | pacing linear; may have children |
| Reading | window | fixed | split, min 30 min | soft | light | |
| Exam prep | window | fixed | split, min 60 min (chunk cost 0.05) | hard | deep | usually `before:` an exam; pointless once late, so never planned after it, or after the exam when its own due is sooner (12.6) |
| Class | fixed | — | — | — | — | event_kind class; usually a series |
| Exam | fixed | — | — | — | — | event_kind exam (15 min kept free before); prep comes `before:` it |
| Meeting | fixed | — | — | — | — | event_kind meeting |
| Appointment | fixed | — | — | — | — | event_kind other |
| Event | fixed | — | — | — | — | event_kind other; any other fixed time |
| Errand | window | fixed | one sitting | none | physical | |
| Chore | window | fixed | one sitting | none | physical | |
| Routine | window | elastic | one sitting | none | — | e.g. meals: lunch 11:30am–2:30pm, 20–45 min; not work, so load rules leave it out (M16) |
| Habit | window | fixed | one sitting | none | null | usually a series with a count per window |
| Goal | window | target | split, min 30 min | none | deep | weekly series; neglect carry 0.5 |
| Side project | anytime | open | split, min 45 min | none | deep | a book, a personal project; fills free time; daily ceiling 1 h |
| Maybe | window | fixed | one sitting | none | null | certainty tentative |

Out of school (setup asks), the school kinds (Assignment, Reading, Exam prep, Class, Exam) are hidden and never guessed (`core/presets.py`, C97).

### 6.3 Series and occurrences

A **series** creates items. It stores:

- a template (any facets);
- an RRULE with a local `dtstart`;
- `per_window`, a count (default 1);
- window offsets.

**Materialization.** A job creates occurrences from today to `materialize_days` ahead (default 120). It runs nightly and whenever the series changes.

- Each occurrence is an ordinary `items` row with `series_id`, `occurrence_date` and `occurrence_n` (1 … per_window). These are UNIQUE together.
- Fixed series give fixed items at the rule's local time.
- Flexible series give window items. With no offsets, each window is one period: release at the occurrence, due at the next one, so a daily series means "once that day" and a weekly one "once that week". A rule that names weekdays (`mon,wed,fri`, `sun`) means those days: each window is that one day, so "gym every mon, wed and fri" isn't planned on Tuesday (M15); one that names days of the month ("rent on the 1st of every month") means those days too (24 Dec). A month too short for its day has it on its last day, and the month after on its own day again ("every month on the 31st": Jan 31, Feb 28, Mar 31; 24 Dec); a fixed series passes such a month over, as Google Calendar does. With offsets, release = occurrence + `release_offset_min` and due = occurrence + `due_offset_min`. With no time given, the occurrence time is `day_start`, so the window is exactly one planning day or week.
- A target typed with no window and no repeat ("MCAT practice /goal ~6h") is a weekly series, its length the target (M15).
- No backfilling: occurrences whose due is before the series was created are not made.
- A flexible window that opened before today and is still open comes in: a weekly problem set added on Wednesday,
  its week starting Tuesday, is due next Tuesday (M16). Yesterday's daily window has closed and doesn't.
- `series_delete` deletes a repeat you made: its undone occurrences go, what you did stays as history (no longer
  linked). An imported calendar repeat is switched off instead (`series_stop`), so the calendar doesn't offer it
  again. An imported repeat's own fields (tag, kind, importance, notes) can be changed with `series_edit`; its
  times follow the calendar (M16).
- `per_window` = 3 with a weekly rule gives three items per week sharing that week's window: "gym 3× a week". A rule ("spread gym over several days") keeps them on different days.
- Occurrences keep the series' plain title, so rules can target it.
- An occurrence of a flexible series whose preset says firmness `none` is `soft`: its window is when it belongs, so finishing late costs `soft_late` instead of nothing (otherwise a weekly chore could drift into the next week's).

**Writing a repeat.** Nobody writes RRULEs by hand. The shorthand (quick-add `every …`, the CLI `--every`, the app's repeat picker) maps to an RRULE, and `describe(rrule)` shows any rule in words:

| Shorthand | RRULE | Shown as |
| --- | --- | --- |
| `mon` | `FREQ=WEEKLY;BYDAY=MO` | Every Monday |
| `mon,wed,fri` | `FREQ=WEEKLY;BYDAY=MO,WE,FR` | Every Mon, Wed and Fri |
| `weekdays`, `mon-fri` | `FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR` | Every weekday |
| `day` | `FREQ=DAILY` | Every day |
| `week` | `FREQ=WEEKLY` (on the start's weekday) | Every week |
| `2w thu`, `other thu`, `second thu`; with more days `other tue and thu` | `FREQ=WEEKLY;INTERVAL=2;BYDAY=TH` | Every other Thursday |
| `month 15`, `month on the 15th`, `15th` | `FREQ=MONTHLY;BYMONTHDAY=15` | Monthly on the 15th |
| `month on the last friday`, `last friday`, `2nd tue` (a number is the month's; the word `second` is every other one) | `FREQ=MONTHLY;BYDAY=-1FR` | Monthly on the last Friday |
| `… until 12-11` | `…;UNTIL=<that date, 23:59:59 local>` | … until Dec 11 |
| `rrule:…` | as written | as `describe` renders it |

Rules are evaluated in local time with `dateutil.rrule`, so "every Monday 8am" stays at 8am across daylight-saving changes.

**Editing.**

- *Edit one occurrence:* edit the item row and set `detached = 1`, so regeneration leaves it alone.
- *Skip one:* set `status = 'skipped'`.
- *Edit from a date on:* the old series gets `UNTIL` the day before. A new series starts at that date. Undone, undetached occurrences from that date on are deleted and regenerated. Detached ones are kept, and the response lists them.
- *Stop:* `active = 0`, and undone future occurrences are deleted.

### 6.4 Relations

`dependencies(item_id, depends_on_id, fraction, lag_min)`: the item may not start until `fraction` (default 1.0) of `depends_on` is done, plus `lag_min`.

- Cycles are rejected when the dependency is added.
- If `depends_on` is fixed, the planner turns the dependency into a release time (item after an event) or a due time (`before:`, which stores the reverse dependency).
- An item whose dependency cannot be met inside the horizon overflows. It is reported as "blocked by <title>", not as late work of its own.

Projects: an item with children has no amount of its own. Its due date is the latest-finish date for its children; a child with no due date inherits it. Its progress is the sum of its children's.

### 6.5 Validation (in `core/items.py`, used by every command)

- `fixed` needs start < end.
- `window` with `hard` firmness needs `due_utc`.
- `target` needs `release_utc` and `due_utc` (the window).
- `open` excludes `due_utc`, `firmness` other than `none`, `one_sitting` and dependencies on it (nothing can wait for an item that never finishes).
- `elastic` needs min ≤ ideal ≤ max.
- `min_chunk_units` ≤ the item's amount.
- `one_sitting` excludes `max_chunk_units`.
- `parent_id` must not create a cycle.
- `tentative` needs a window.
- Every violation is a `ValueError` naming the field. The API returns it as 400 with that field.

### 6.6 Titles and length estimates

**Normalizing a title** (`core/textnorm.py`). `norm(title, area=None)` turns a title into a list of plain words in seven fixed steps:

1. Unicode NFKC, casefold, strip accents.
2. Insert a space at every letter–digit boundary: `ps4` → `ps 4`, `cs1110` → `cs 1110`.
3. Every character that isn't a letter or digit becomes a space; split on spaces.
4. If the item has an area, remove the word sequence equal to the normalized area name (`cs 1110`), since the area is compared separately.
5. Replace each whole word found in `text.abbreviations` with its phrase (`ps` → `problem set` never touches `psych`). The same table holds synonyms you want treated as equal.
6. Number words one … twenty become digits. A Roman numeral i … xx becomes digits only directly after a word in `text.numbered_words` (`part ii` → `part 2`, but the `i` in `what i learned` stays). Leading zeros are dropped.
7. Drop the words in `text.stopwords` (default: a, an, the, of, for, on, to).

| Typed (area CS 1110) | Words |
| --- | --- |
| `PS4 (CS 1110)` | problem set 4 |
| `Problem Set #4` | problem set 4 |
| `HW IV – Part ii` | homework 4 part 2 |
| `Reading for Week 03` | reading week 3 |

Two forms come from the words. **Identity text** keeps every word; duplicate checks use it, so problem set 3 and 4 stay different. **Type text** drops numbers; estimates use it, so problem set 3 and 4 count as the same kind of work. Rule scopes compare titles by identity text, so `title = "shower"` matches "Shower", "shower!" and every occurrence of a daily Shower series.

**Estimating a missing length** (`estimate/durations.py` `guess_length`, wired in one place, `commands/estimates.py` `friday_guess`; rewritten 22 and 24 Dec). Adding with no length, the "Friday decides" button (a length of null, on `add` and `edit`), the details' "Friday would say" and the Inbox's guess all ask the same function, so the rule can change without the screens. History = completions of any kind in the last `estimate.window_days` (365) whose actual source is `timer`, `review` or `retro`, more than 0 minutes, not on a break, since the last Start over.

1. **Where it starts** (`estimate/size.py`, 24 Dec). The size its title says, else its notes: "problems 1-8, 12" is nine, "pp. 40-72", "ch. 4 and 5", "1500 words", "a 5-page paper", each with the minutes most people need for one. Else what its instructions say, for an assignment from Canvas or a school's calendar link: counted as a careful person would (`estimate/instructions.py`: not the points, "3 pages max", extra credit, what a quiz covers), nothing where it can't be told. Read on your computer, no AI asked, and of the instructions only the count is kept (22.1). With no size, its preset's usual length.
2. **What you timed moves it** (`estimate/lengths.py`). Each timed length says how far off its own start it was; those are averaged in log minutes (twice as long is as far off as half as long), each as much as its work is like this one: all are yours, some of the same kind, some share the title's words (whole words, numbers out, each with its own tag's words in; sharing only the tag isn't alike). This is a Gaussian process in closed form, and how much your lengths vary is learned from them by which spread and chance make them likeliest. The latest 200 count.
3. **The range.** The same sum says how sure it is: `range` is where it falls two times in three.

It is rounded up to a quarter hour, the same with a hard deadline or without. `estimate_detail` stores `method` (`similar`, `size`, `kind` or `usual`: the first thing it goes by), `range`, `size`, how many were alike (at least `min_similarity`, 0.5, of the longer title's words; its own tag's first, then the most alike, then the latest: the best `k`, 5), each with its minutes, and what the kind takes, and, with a size, `over` (how those alike ran against what theirs would take, when they all ran the same way) or `timed` (how many of anything were timed). `still_to_do` (`core/left.py`) is what's left of work under way, from its range, the time so far and the share done (section 8).

**Where it shows** (24 Dec). The details draw the range as a bar on a log scale and the length as a mark on it, with why under it, said only from what `estimate_detail` holds (`web/src/todo/lengthWords.ts`): *"3h to 5h 15m, most likely 4h: 8 problems, and the 2 like it you timed took a third longer than usual."* With a length of yours: *"Your length. Friday would say 3h to 5h 15m, most likely 4h."* One decided before 24 Dec has no range and keeps the words it had. The add box says it as you type (*"~3h: 2h to 4h"*, or *"4h, yours"*): `parse` answers with `guess`, from the function `add` asks. Insights says how well it does (`commands/insights.py` `lengths_judged`): each finished to-do guessed only from what was timed before it, how far off that typically was and how often the time it took was in the range, beside the lengths you typed; from 30 timed on, the first 10 only learned from. `friday_estimate_units` is computed for every new item, even when you give a length, so Friday's own accuracy can be measured. A length you gave changes only when you change it or press the button; one Friday decided is decided again when the title's words, the size it, the notes or its instructions say, the tag or the kind change. **The length shown is the length planned**, except for work you run over on, whose cushion the details say (`planner/cushion.py`). Until 22 Dec a kind could also be planned at a share of its length (75%), said nowhere.

**When the range matters** (24 Dec). Two things follow from it, both only for a length Friday decided. Work with a hard deadline is planned early enough for a slow one: `room_to_run_over` (section 12) keeps the rest of its range free before its due. And when even that can't be, the Inbox asks once, *"How long is Lab 6? Anywhere from 2h to 7h. At 7h it isn't done by Fri, Oct 23, 5pm."*, with the least, the likely and the most as answers, and Not sure. `planner/range_matters.py` finds these with each plan: on time at the likely length, late (itself, or other work) at the longest, by the earliest-due-first check section 14 uses; it forgets meals and each day's most, so it asks only when there's no doubt. One question at a time, the soonest due first.

**How your estimates run.** Per area, take the last `bias_window` (20) completions that have both your typed estimate and a real actual time. Ratio = actual ÷ your estimate. With at least `bias_min_samples` (5) ratios, let m be the median and consistency the share of ratios on the same side of 1 as m. If m > `bias_threshold` (1.15) or m < 1 / 1.15, and consistency ≥ `bias_consistency` (0.7), quick-add suggests your estimate × m (rounded up) next to the length chip. Accepting sets `duration_source = estimate` and keeps your typed value in `your_estimate_units`. Ratios always use what you typed, never an accepted correction, so corrections don't feed back into the ratio. Learning (section 21) replaces this in M9.

---

## 7. Data model

One SQLite file, WAL, foreign keys on, `STRICT` tables, `CHECK` on every enum. Numbered migrations, version in `PRAGMA user_version`. No ORM: dataclasses in `core/` and plain SQL in the modules that own each table. **Every table has `user_id INTEGER NOT NULL DEFAULT 1`** (section 23).

| Table | Key columns | Notes |
| --- | --- | --- |
| `users` | id, name, timezone | One row in the personal build |
| `areas` | id, name, color, archived | |
| `series` | id, template (JSON facets), rrule, dtstart_local, per_window, release_offset_min, due_offset_min, active, timestamps; later external_id, min_gap_days, zone, ends_on, stopped_items, ended_items | |
| `items` | id, title, notes, preset, area_id, tags (JSON), parent_id, every facet column from 6.1, event_kind, blocks_time, buffer_before_min, buffer_after_min, status (`todo` `done` `dropped` `skipped`), series_id, occurrence_date, occurrence_n, detached, duration_source (`you` `estimate` `preset`), your_estimate_units, friday_estimate_units, estimate_detail (JSON), timestamps, completed_utc; later color, free, long_term, expires (pointless once late, 12.6), background | Fixed items, flexible items and shoves all live here |
| `dependencies` | id, item_id, depends_on_id, fraction, lag_min | |
| `pins` | id, item_id, start_utc, end_utc, kind (`preferred` `locked`), created_utc | Your placements. They survive replans; ids are stable |
| `plans` | id, created_utc, generation, reason, status (`current` `replaced` `preview` `waiting`), stage_values (JSON), solve_seconds, report (JSON) | Only one current plan (partial unique index). No plan has waited since 27 Oct (15.3) |
| `blocks` | plan_id, item_id, start_utc, end_utc, cost (JSON), tentative | Key `item_id@start_utc`. No state column: what happened lives in `progress` |
| `progress` | id, item_id, start_utc (null for slider), end_utc, minutes, source (`timer` `review` `slider` `retro` `assumed`), block_key, created_utc | Section 8 |
| `timer` | item_id, start_utc | One row per running timer: up to 3 at once with `start … alongside` (section 8) |
| `reviews` | date, submitted_utc | Which days were reviewed |
| `completions` | item_id, area, preset, norm_title, your_estimate_units, friday_estimate_units, actual_minutes, actual_source, completed_utc | Copied at completion so history survives later edits |
| `day_overrides` | date, bedtime, wake, margin_min, cap_hours | |
| `pace_periods` | id, pace_name (null = custom), dials (JSON), start_date, end_date (planning dates, inclusive; null = until changed), created_utc | Section 17.6. At most one period covers any day; days with none use the default pace |
| `settings` | key, value (JSON), version, updated_utc | Section 17 |
| `command_log` | id, at_utc, actor, command, input (JSON), result (JSON), undo (JSON), idempotency_key (UNIQUE), undone_by | Section 9 |
| `notifications` | id, kind, item_id, dedup_key (UNIQUE), channel, sent_utc, acted | Unused since notifications were removed (section 20) |
| `comparisons` | id, asked_utc, plan_a (JSON blocks), plan_b, features_a (JSON), features_b, answer (`a` `b` `skip`), answered_utc, source (`question` `drag`), dials (JSON) | Section 21.2; drags are stored here too, with the plan before and after |
| `learned_profile` | version, created_utc, theta (JSON), answer_noise, state (JSON), proposals (JSON), wall_decisions (JSON), evidence (JSON), status (`suggested` `active` `rejected`) | Section 21.8 |
| `checkins` | date, state (`tired` `normal` `motivated`) | Only when state inference is on |
| `push_subscriptions` | id, endpoint, keys (JSON), created_utc | Unused, as above |
| `job_runs` | name, last_run_utc, last_status, last_error | |
| `kv` | key, value | Plan generation, last solve, answered decisions, etc. |
| `sources`, `raw_inputs`, `suggestions` | section 22.1 | The Inbox: where things come from, what was read, what it proposes |
| `event_writes` | id, item_id, op (`save` `delete` `repeat` `delete_from` `end_repeat` `move`), calendar_id, rule, queued_utc, tries, error, done_utc | Changes to events waiting to be written to their calendar |
| `source_writes` | id, source_id, external_id, item_id, op (`done` `reopen`), created_utc, tries, error, done_utc | A connected app's to-do marked done or reopened there |
| `meals`, `naps`, `sleep_marks` | the meal, nap or mark (`bed` `up` `ready` `done`) with its times | Meal and sleep tracking (`meal_tracking`, `sleep_tracking`) |
| `vacations`, `vacation_ticks` | a break's name, dates and how it plans; each day's ticked-off items | Breaks: days with no times planned |

The migrations (`core/migrations/`, 50 so far) are the full schema.

---

## 8. Progress, drift and review

Progress is recorded, never inferred silently. `remaining(item)` = amount − progress inside its window. Progress comes from:

| Source | When written |
| --- | --- |
| `timer` | `stop` (or `done` while running) writes the session |
| `review` | The review: done (the block's minutes), some (`minutes`), or not done (nothing) |
| `slider` | `progress` command: "about half done" sets total progress to that share of the amount |
| `retro` | `log` command: "I did X from 7pm to 8:30pm" |
| `assumed` | End of planning day: for unreviewed past blocks of that day, written per `planner.assume_unreviewed` (`done` default, or `not_done`) |

Rules:

1. **During the day**, before the review, unreviewed past blocks of today count as progress when `assume_unreviewed = done`. They are not written yet, so the review can still correct them. A timer session that overlaps a block replaces that block.
2. **A running timer** is an overlay on the plan, never a change to it (M16, rebuilt). `start` records the moment to the second and replans nothing; the bar ticks from it, and the calendar draws the session from its start to now. A replan that happens meanwhile (another command, a block boundary) holds the timed item at now for `timer_hold_min`: those slots are `held`, which `minimize_changes` weighs like a preferred pin (×`preferred_multiplier`) without their being one, so no block edge splits the block around them; and a hold's worth of the item stays remaining however long the timer has run, so timing past its length extends it in the plan and reflows what came after (scenario 21). Nothing is locked: the earlier lock split the block around it into pieces, was dropped whenever it couldn't fit, and every Start replanned. `stop` writes the session to the nearest minute (under `planner.shortest_sitting_min`, 5 minutes, nothing, and it says so) and replans, since what's left changed. `done` while timing stops it first. `start` with `alongside` times something beside what's running (laundry while you read), up to 3 at once; without it, starting one stops the others.
3. **Not started?** The block was never recorded. Remaining is unchanged, and the next replan places it later. Nothing needs confirming.
4. **The review** asks only the gaps, by task, in the Inbox: ended blocks with no timer, no answer and the task still open (`commands/progress.py` `day_gaps`). You answer each task with `review_task` (all done, some minutes, none, or the whole task finished), which writes `review` rows for its blocks, replacing an earlier answer; once every gap is answered the day is marked reviewed. With `assume_unreviewed = not_done`, untimed blocks are planned again and nothing is asked. `review_submit` still answers a whole day at once, for the CLI and the API.
5. **What's left** (24 Dec) is decided in one place, `planner/progress.py` `stand`, and the details, the plan, the Now bar and the phone all ask it. A length you typed is kept: what's left is that less what's done. One of Friday's moves with the work: the time so far and the share you say is done are weighed with the guess and its range (`core/left.py` `still_to_do`), so its `duration_min` is always what's done and what's left, to the quarter hour, and past the guess there is still some left, planned, until you say it's done. Time only assumed done is taken off as it is, since it says nothing of how long the work takes; nor does the timer when less than a third of "half done" was timed. While it's timed, `left_after` is what will be left as the time goes, for the pages and the phone that count between answers. When a length changes hands, as much stays done as before.
6. **Completion.** An item whose remaining reaches 0 is shown as "finished?" in the review and in its To-do row. You confirm with one tap (`done`). Unconfirmed, it stops being scheduled, and the next review asks again.
7. `done` writes the `completions` row. Actual time is the timer total if there is any, else the review and retro total, else the planned total marked `assumed`. Only `timer`, `review` and `retro` sources are learned from.
8. **Open items** have no remaining amount. Their progress is still recorded (it feeds stats and today's daily ceiling), and they stay in the plan until you mark them done or drop them.

---

## 9. Commands

### 9.1 The registry

Every action is a command, defined once:

```python
@command("pin", mutates=True, affects_plan=True)
def pin(ctx: Ctx, inp: PinInput) -> PinOutput: ...
```

- `PinInput` and `PinOutput` live in `api/commands.py`, so the CLI can import them.
- `ctx` carries the db connection (inside the command's transaction), the clock, the actor, settings, and an undo recorder.
- Queries are registered the same way with `mutates=False` (`@query`).

From the registry:

- **HTTP:** `POST /api/c/<name>` for commands and `/api/q/<name>` for queries: `GET` when the input fits a query string, else `POST`. Both are typed in OpenAPI.
- **CLI:** one Typer command per entry (section 19), from `api/verbs.py`, which `scripts/make_verbs.py` writes from the registry.
- **MCP (M10):** one tool per entry, with read-only and read-write scopes. What only you may do (`registry.YOURS_ONLY`: tokens, keys, connections, updates, …) is left out of MCP and refused to an assistant's token.
- **iPhone:** the phone may run only `registry.PHONE_COMMANDS` (quick add, the timer, done, moving or skipping a block, the Inbox's answers, …), and undo only what it did.

### 9.2 Every mutating command

- Runs in one transaction. On success it appends `command_log` with the actor, input, result and undo data.
- **Undo data** is the list of rows before the change (inserts → delete by id; updates → previous row; deletes → full row).
- `undo {command_id}` applies it if none of those rows changed since. Otherwise it is refused, naming the later command. Undo is itself a command and can be undone.
- **`preview: true`** runs the command, computes its effect (provisional placement and changed items), and rolls back. `preview: "full"` also runs a full solve in the worker and returns the change list. Agents and the palette use this to show "this would move PS4 to Thu".
- **`idempotency_key`** (optional): a repeat with the same key returns the stored result without running again.
- **Actor** comes from the request: the web and Mac apps → `you`, CLI → `cli` (`X-Friday-Client: cli`), the iPhone app → `phone` (`X-Friday-Client: phone`), a token → `mcp:<name>`; jobs run as `job`, `friday.toml` as `config`, a trusted calendar or a connected app as `sync:<source>`.
- If `affects_plan`, it raises the plan generation; the quick placement follows from the placer (3.3), and a preview returns it in the response.

### 9.3 The vocabulary

The core commands and queries are below. The full list, about 250 of them (the Inbox, decisions, connected apps, the phone link, breaks, meals and sleep, …), is `api/verbs.py`, each with its one-line summary.

| Command | Does |
| --- | --- |
| `add` | Create an item from fields or from a quick-add line (`text`) |
| `edit` | Change an item's fields (`from_date` for series edits) |
| `drop` · `reopen` | Drop an item; undo a drop or a done |
| `done` | Complete an item (optional actual minutes) |
| `progress` | Set progress as a share of the amount |
| `start` · `stop` | Timer. `start` changes nothing in the plan; `alongside` times it beside what's running (section 8 rule 2) |
| `log` | Record past work, or something that happened (creates a fixed item if needed) |
| `pin` · `unpin` | Place an item at a time (preferred or locked), or remove its pins ("let Friday decide") |
| `shove` · `unshove` | Clear time (section 15.4) |
| `depend` · `undepend` | Add or remove a dependency |
| `series_add` · `series_edit` · `series_stop` · `skip` | Repeats |
| `area_add` · `area_edit` | Areas |
| `template_apply` · `template_save` | Make a project from a template; save a project's steps as one |
| `review_task` · `review_submit` | Answer the review for one task's time that day; or a whole day at once (section 8) |
| `settings_set` | Change one settings key (validated, versioned) |
| `pace` | Switch to a saved pace, or set dials directly, from now for a duration (`for 5d`, `until sun`) or until changed. Switching to the default pace ends the current period (section 17.6) |
| `pace_save` · `pace_delete` | Create or edit a saved pace (from given dial values, or from the dials in effect now); delete one |
| `replan` | Solve now |
| `resolve` · `lock_keep` | A lock that makes work late (section 15.3): let the listed locks move (they become preferred pins; an event's hold lets work in) and replan; or keep them, asked again only if the work gets an hour later |
| `late_accept` | Leave work late rather than take one of triage's options; the answer stands a day, then until the work gets an hour later |
| `compare_answer` | Answer a comparison: `a`, `b` or `skip` (21.4) |
| `proposal_answer` | Accept or refuse a proposed rule (21.5) or a wall question (21.6) |
| `checkin` | Record today's state (only when state inference is on) |
| `learn_apply` · `learn_reject` · `learn_reset` | Approve or reject suggested weight changes; reset a learning module |
| `undo` | Undo a command |

| Query | Returns |
| --- | --- |
| `now` | Current item, next item, safe swaps, alerts, and fits for the current gap (section 14) |
| `fits` | Items that fit a given gap, safe, best first |
| `plan` | Blocks and fixed items in a range, with day totals |
| `items` | Filtered item list with remaining, slack, scheduled chip and status |
| `item` | One item with blocks, progress, dependencies and estimate detail |
| `parse` | Quick-add parse result with spans for chips |
| `why` · `why_not` · `changes` · `preview_weights` · `rule_totals` | Explanations (section 16) |
| `triage` | Options when work does not fit |
| `review` | Today's review sheet |
| `paces` | Saved paces, the default, the dials in effect now, and the current period's end |
| `projects` | Open projects with their descendants, rolled-up progress, planned finish and on-track status |
| `load` | Planned hours against room, week by week: the plan inside the horizon, the allocator's forecast past it |
| `questions` | Pending comparisons, rule proposals and wall questions, asked in the Inbox |
| `learning` | The learned profile: multipliers with evidence, answer noise, state and gate status, proposals, digest |
| `stats` · `status` · `settings` · `log_list` | Insight and system |

### 9.4 Quick-add grammar (`core/quickadd.py`)

One line becomes an `add` input. Tokens may appear in any order, and what remains is the title.

| Token | Meaning | Example |
| --- | --- | --- |
| `#name` | area (a new name is shown as "new area") | `#cs1110` |
| `+tag` | tag | `+reading` |
| `due D` / `by D` | due date (no time = 11:59pm); the day and the time in either order; with `every R`, each time's due. `due 11:59` is that night on a 12-hour clock; a day Friday can't read, or one past the year 9999, stays in the title | `due tue 5pm`, `due 5pm tue`, `due every fri 5pm` |
| a bare `D` with no time | due that day, as an errand | `groceries sat` |
| `from D` | release | `from mon` |
| `at D` [`for DUR`] | fixed time; a date with a time needs no `at`, and a bare length after it needs no `for` | `at fri 3pm for 1h`, `sat 3pm 30m` |
| a time beside long work | the time is when it's due: schoolwork by its title (or its typed kind) with a length over 3 hours, one sitting, and no `for` or end; what you go to and anything shorter stays an event that long | `essay 10h mon 3pm`; `exam 3h mon 9am` is an event |
| `~DUR` / `~DUR-DUR` | length / elastic range (a bare `2h` is a length too) | `~3h`, `~20m-45m`, `2h` |
| `open` (last word) | an open item, preset Side project | `read dune open` |
| `every R` [`Nx`] | series; count per window. `until D` ends it wherever it's said; an `every` Friday can't read stays in the title, and the add box says it won't repeat | `every week 3x`, `every mon, wed and fri`, `every wed 7pm-9pm until dec 10` |
| `Nx a week` / `N times a week` / `twice a week` | weekly series, N per week | `gym 3x a week` |
| `!N` / `!high` / `!low` | importance | `!4` |
| `@deep` `@light` `@physical` `@social` | energy | |
| `after:X` / `before:X` | dependency on an item by title or `T12` | `after:"PS4 draft"` |
| `/preset` | preset | `/errand` |
| `maybe` | tentative | `store run maybe sat-sun ~2h` |
| `one-sitting` / `split` | shape | |

Forms (`core/dates.py`, parsed on the server against its own clock and timezone; the CLI sends text):

| Kind | Forms | Meaning |
| --- | --- | --- |
| Date | `today`, `tomorrow` (`tmrw`), `mon` … `sun` (`tues`, `thurs`), `+3d` / `in 3d` / `in 3 days` / `in a week` / `in 2w`, `this fri`, `eod`, `10-14`, `10/14`, `10/14/26`, `oct 14`, `oct 14th`, `sept 5`, `oct 14 2027`, `the 14th`, `the 14th of oct`, `fri oct 16`, `2026-10-14`, `next week`, `next fri`, `eow`, `eom` | A weekday is its next occurrence, or today if today is that day. `MM-DD`, `MM/DD` and `oct 14` are the next occurrence (`feb 29`: the next leap year's). `the 14th` is the next month's that has one, this month's if it's still ahead; in quick add only with `on`, `due` or a time beside it and no noun after it (`the 1st floor` is a floor). A weekday and its date are one day. `next week` = next Monday, `next fri` = that day of next week, `eow` = Sunday, `eom` = the month's last day. `in` counts days or weeks in digits or words up to twelve (`in two weeks`); after `due`/`by` also hours and minutes from now (`due in 2 hours`, `by in 30 min`), as the due picker reads them |
| Time | `15:00`, `3pm`, `3 PM`, `3 p.m.`, `9:30am`, `noon`, `midnight` (11:59pm) | Joined to a date with a space, `@` or `at`: `fri 3pm`, `10/30 at 9am` |
| Time range | `3-4pm`, `7:30pm-9pm`, `10:10-11:25`, `3pm to 4pm`, `from 3 until 4pm`, `between 3 and 4pm`, `9am to noon` | A fixed item's start and end; the start takes the end's am/pm (`11-1pm` is 11 to 1), and an end before the start is the next day's (`11pm to 1am`, `22:00-6:00`), as is a midnight end. An end with no am/pm is the first such time after the start, past midnight when the start says pm (`9pm-11`, `10pm-1`, `8pm-12`). Dinner at `7:30` is the evening's |
| Two bare numbers | `lab every thu 1-4`, `lab 1-4 every thu`, `study fri 2 to 5` | The hours, read as `1:00-4:00` is, in a line that says its day and no time: anywhere beside a repeat on days, else right after the day. Not when they number or count something (`ch 1-4`, `sets 3-5`, `2-3 pages`) |
| Not sure | a second time with its length, a number that counts something (`read 10-14 pages`), `to` between other words | Stays in the title: nothing typed is dropped |
| A day there isn't | `feb 30`, `2/30`, `thu jan 8` when that's a Friday, `the 1st and 15th` | Stays in the title with the time said beside it, never made today's; the add box says so |
| Due with no time | — | 11:59pm local |
| Length | `30m`, `90m`, `1h`, `1.5h`, `1h30m` | Flexible items round up to 15 min; fixed items are exact |
| Repeat | the shorthand in 6.3 | |

The result is a `ParseResult`: input fields, a span per recognized token (for chips), and warnings (ambiguous date, unknown dependency). With no preset given, one is inferred, first match wins: a time range with its own length is a window, so an Errand (unless it's a meal); `open` → Side project; a meal's title → Routine; a fixed time → Event (Class when it repeats and the title reads like a class); `maybe` → Maybe; what the title says it is, when you have that kind (`core/guess.py`: "quiz prep" is Exam prep, "problem set" an Assignment); a repeating to-do with a due that isn't schoolwork → Errand; then, with a due, an Assignment when the title has a course code, else a Task; with no due (a bare day too), an Errand (C97). A due you give makes even an errand's deadline hard, unless you set the firmness. No length → the estimator, else the preset default.

---

## 10. Engine overview

The engine is pure: frozen inputs in, a solution out. It never reads the database, the clock or the network. Its parts:

| Part | Horizon | Resolution | Answers | How |
| --- | --- | --- | --- | --- |
| Allocator (section 13) | `allocator_weeks` (12) | one bucket per day | How many hours of each item go on which day; weekly quotas; pacing | A small LP, ~0.2 s |
| Scheduler (sections 11–12) | `horizon_days` (14) | 15 min (days 0–6), 30 min after | Exactly when, under every rule | **An energy sampler with walls**: construction, repair, simulated annealing (section 11) |
| Deadline fallback (11.10) | `horizon_days` | as the scheduler | The least-late plan when construction and repair leave lateness | CP-SAT on the deadlines stage only |
| Executor (section 14) | until the latest hard deadline | exact minutes | What now; is this deviation safe; slack; instant provisional placement | Earliest-deadline-first, milliseconds |
| Evaluator (11.12) | — | — | The exact stage values, per-rule totals and hard-rule violations of any plan | Plain Python, independent of the scheduler |

Inputs are frozen dataclasses built by the planner. They can be pickled, so they cross into the worker unchanged.

**Why a sampler and not CP-SAT.** A faithful staged CP-SAT build of this problem missed its speed targets by 2–9× (cold p90 20–31 s, warm 18–26 s), was not deterministic with several workers, and on a busy laptop met avoidable deadlines on as few as 30% of instances. The sampler with walls plans a week in about 1.3 s (p90 2.9 s), replans in under 1 s, meets every avoidable deadline in every experiment, and ties or beats CP-SAT given 30 s on every comparable stage. Solvers stay only where they are exact and needed: an LP for the allocator, and CP-SAT for the deadline fallback in overloaded weeks. The research behind these numbers compared four representations (a strict Boltzmann-machine/QUBO encoding, slot assignment with penalties, slot assignment with walls, CP-SAT hybrids); only walls kept the deadline guarantee.

---

## 11. Scheduler: an energy sampler with walls

The scheduler holds a plan as "which item owns each slot". Every rule from section 12 is compiled into arrays, so the cost of any change to the plan can be computed incrementally and exactly. Hard rules are **walls**: a move that would break one is never taken. A plan is found in four steps: construct a start plan that honors every hard rule, repair it if it is late, fall back to CP-SAT's deadline stage if lateness remains, then anneal.

### 11.1 Inputs (`engine/problem.py`)

**EngineItem**, one per flexible item being scheduled:

| Field | Meaning |
| --- | --- |
| `key` | `item:42` |
| `title`, `area`, `tags`, `preset`, `energy`, `importance`, `firmness` | Copied from the item (for scopes and prices) |
| `amount` | `fixed`, `elastic`, `target` or `open` |
| `daily_ceiling` | Open: units per day, minus today's progress for day 0 |
| `need` | Fixed: remaining units |
| `min`, `ideal`, `max` | Elastic: in units, minus progress (not below 0) |
| `target`, `cap`, `progress` | Targets: units in the window, including neglect carry |
| `release_utc`, `due_utc`, `window_is_hard` | `window_is_hard` is true for tentative, elastic and target items, and for work that's pointless once late (12.6): they may not pass their window end |
| `shape`, `min_chunk`, `max_chunk`, `chunk_cost` | As in 6.1 (chunks in units) |
| `size_hours` | Full amount in hours (for size-proportional costs) |
| `tentative` | Excluded from `minimize_changes` and from change lists |
| `allowed` | Sorted slot indices it may use, after pruning |
| `locked`, `preferred` | Slots from its pins |
| `current` | Slots it holds in the current plan |
| `depends_on` | List of (key, fraction, lag_units) for dependencies on flexible items |
| `quotas` | Week key → units, from the allocator |

**Problem** = the grid, the items, the fixed occurrences in the horizon (title, kind, tags, start, end, buffers), one `Night` per planning day (bedtime, wake, margin, debt multiplier), the day caps in units, the rules, the energy map, the learned weight multipliers (section 21), and one `DayScales` per planning day: the factors the day's dials produce (section 17.6). Rules read dial effects only through `problem.scales[day]`, never the dials themselves, so the mapping from dials to behavior lives in one place (`core/pace.py`).

### 11.2 Pruning (`engine/prune.py`, run by the planner)

Slot s is removed from item i's allowed slots if:

1. it starts before i's release;
2. `window_is_hard` and it starts at or after i's due;
3. it overlaps a fixed item that blocks time, buffers included;
4. it lies in a protected sleep core;
5. it is locked to another item;
6. an applicable rule's `forbids(i, s)` is true;
7. exam focus holds the item off until an exam that ends after s starts, or the item is open and its day's pace has no room for open-ended work.

6 and 7 say where Friday may place work, so they leave the time you gave it yourself: a pin, a drag, the running timer.

Locked slots are always kept. Pruning is the first wall: no move ever places an item outside its allowed slots.

### 11.3 State

- `owner[s]` ∈ {−1} ∪ items (int16) for every slot s of the grid; −1 is free. "One thing per slot" holds by construction.
- A **chunk** is a maximal run of consecutive slots with the same owner. "Consecutive" means consecutive in time, across the 15/30-minute zone boundary.
- `placed(i)` = Σ units(s) over i's slots. **Overflow** is derived, never chosen: `over(i) = max(0, need(i) − placed(i))` for fixed-amount items.
- Every move and every count works in **units**, not slots: a 30-minute slot is 2 units. Counting slots instead silently traps work in the fine zone.

### 11.4 Walls (the hard rules)

A plan is **valid** when it breaks none of these. The checker (`engine/checker.py`) lists every violation of any plan; the kernel re-checks only the items a move touches (and their dependents) and rejects the move if any check fails.

| # | Wall | Rule |
| --- | --- | --- |
| W1 | One thing at a time | By construction of `owner` |
| W2 | Allowed slots | i only in `allowed(i)` (11.2) |
| W3 | Locks | Every locked slot of i is owned by i |
| W4 | Amounts | Fixed: `placed ≤ need + 1` (the extra unit lets a 30-minute slot hold a 15-minute remainder). Elastic: `placed ≤ max`. Target: `placed ≤ cap`. Open: per day, `placed ≤ daily_ceiling` |
| W5 | Daily cap | Per planning day, total units of flexible work ≤ the day's cap (today's less what's done today). Meals, and repeats a break with no work still plans, aren't counted (`capped`) |
| W6 | One sitting | At most one chunk, and either the whole remaining amount or nothing |
| W7 | Chunk length | Every chunk of a split item is between `min_chunk` and `max_chunk` units (a chunk shorter than the minimum is allowed only when it is the item's whole remaining amount) |
| W8 | Dependencies | B may own a slot starting at t only if, by t − lag, A's placed units plus progress reach ⌈fraction × total_A⌉ |
| W9 | Protected deadlines | An item that is complete and on time in the start plan is **protected**: it may only use slots ending by its due, and may never lose units |

W9 is what makes the deadline guarantee monotone: once the start plan has an item on time, no later step can make it late. Items late at the start are not protected; their lateness is the deadlines stage of the energy, weighted so heavily (11.5) that moves can only shorten it.

### 11.5 Energy

**Compiled model** (`engine/compile.py`). The problem is flattened into arrays once per solve:

- per-stage price tables `price[k, i, s]` (points per slot, from every price rule, already × hours(s) and × `scale`), and overflow prices per unit;
- every measure (hinge rule) as a sparse linear expression over: units of item i in slot s, chunk-start indicators, overflow, and "any of group g on day d" indicators, each with its convex hinge curve. Coefficients are integers, rounded exactly as section 12 rounds them;
- per-rule copies of the price tables and measure lists, for explanations;
- the wall data: allowed slots, locks, windows, chunk limits, one-sitting flags, dependency lag tables, day caps, protected items.

**Stage values.** `V_k(x)` is the exact integer value of stage k (deadlines, wellbeing, preferences): the prices of occupied slots, plus overflow prices, plus the hinge costs of the stage's measures. It equals what the evaluator (11.12) computes for the same plan, to the integer.

**Search energy.** `E(x) = Σ_k w_k · V_k(x)`. The stage weights depend on the phase of the stage policy (11.8): `w = (10⁶, 1000, 1)` in the main phase.

**Incremental deltas.** A slot changing owner updates the prices of that slot, every measure the slot appears in (with the change in hinge cost), the chunk-start indicators of the two neighboring slots, the any-group counts and overflow. A move's Δ is the sum. **Exactness is an invariant, enforced by tests**: after any sequence of random moves of every kind, the kernel's stage values equal `evaluate()` and its violation counts equal `check()` (24.1).

### 11.6 Start plan, repair and the deadline fallback

1. **Construct** (`engine/construct.py`, under 50 ms at 150 items).
    - Order items by earliest effective deadline. A dependency source inherits the earliest deadline of its dependents, and sources are placed before the items that depend on them.
    - Place each into the earliest free slots that honor every wall: windows, the day cap, chunk minimums and maximums (keeping legal remainders), one-sitting runs, dependency readiness. Hard-deadline items use on-time slots first.
    - Elastic items are placed too, after hard ones, by their window's end: as long as fits under their max, at least a chunk (M16; a meal left for the sampler to grow from nothing in a narrow gap between classes was often never found). An elastic item kept from the previous plan stays as it is. Target and open items start empty; the sampler places them.
    - **Warm start:** with a previous plan, every block still allowed is kept and only missing amounts are placed.
    - If locks make construction leave violations, those locks become preferred pins (the lock checks in 15.2 do the same) and construction reruns.
2. **Repair** (`engine/repair.py`), only if the start plan has late work: the sampler on the deadlines stage alone, with walls replaced by penalties of 10⁹ so it can pass through invalid states, for `engine.repair_steps` (400k) proposals. The best **valid** state seen is kept if it is less late.
3. **Deadline fallback** (11.10), only while lateness remains. The order depends on size:
    - up to `engine.fallback_threshold` (60) flexible items: CP-SAT's deadlines stage first (hinted with the repaired plan), then the wall sampler;
    - above it: the wall sampler first for its budget, then CP-SAT hinted with its plan.

    Every step keeps the less late of the two plans.
4. **Anneal** (11.7–11.9) from the result, with W9 protecting every item that is now on time.
5. **Sittings** (`sittings_placed`, 24 Dec), only when work for one sitting was left out: the moves go a piece at a time and can't clear a gap that split work already shares. Each day's best run for it (on time first, then the least work in the way) is filled, that work put back round it, and a short warm anneal runs from each while the sitting is protected as on-time work is. The best replaces the plan only when it's better in the stages' order; nothing on time is made late.

**The guarantee, stated precisely.** Every plan Friday returns is valid. An item that is complete and on time in the start plan is never made late. The start plan has zero lateness whenever construction, repair or the fallback finds such a plan. In the research this happened on every instance where zero lateness was possible (72/72, 36/36 adversarial, 288/288 simulated semester weeks), but finding one is NP-hard in general, so the fallback stays and its use is logged. When lateness is unavoidable, the remaining lateness is reported per item and goes to triage (section 16).

The earliest-deadline-first test in section 14 ignores day caps, chunk lengths, one-sitting items and dependencies. It is a necessary condition, used for quick checks, never as proof that a zero-late plan exists.

### 11.7 Moves (`engine/moves.py`)

Each step proposes one move, chosen at random with these relative weights; the kernel computes its Δ and its wall checks, and the sampler accepts or rejects it.

| Move | What it does | Weight |
| --- | --- | --- |
| shift | Move a chunk 1–4 slots earlier or later | 1 |
| far shift | Move a chunk anywhere in its item's window | 1.5 |
| swap | Swap two equal-unit chunks of different items | 1 |
| split | Cut a legal-size piece off a chunk and move it elsewhere | 1 (essential: without it wellbeing is 3× worse, because walls forbid breaking long runs one slot at a time) |
| merge | Move a chunk next to a sibling chunk of the same item | 1 |
| transfer | Move k units between two chunks of the same item | 1 |
| grow | Extend a chunk by one slot | 1 |
| shrink | Shorten a chunk by one slot | 0.5 |
| insert | Add a new chunk (the minimum chunk, or the whole amount for one-sitting items) | 1 |
| drop | Remove a chunk | 0.3 |
| eject | Move a chunk onto another item's chunk, and re-place the displaced one | 0.5 |

Insert, drop and shrink are essential for elastic, target and open items, which start empty. The weights are starting values from the research; tune them on the benchmark.

### 11.8 Sampler

- **Acceptance:** Metropolis, accepting with probability `min(1, exp(−Δ/T))`.
- **Schedule:** geometric, from `T0 = 0.1 × m` to `T1 = 0.003 × m`, where m is the median |Δ| over 1,500 random valid moves from the start plan that leave the deadlines stage unchanged. (Including deadline deltas would set T near 10⁹.)
- **Stage policy** (`engine.stage_policy`):
    - `lexpolish` (default) — 60% of the steps on `E = 10⁶ D + 1000 W + P`, then 40% on `P` with wellbeing capped at the value reached and deadlines capped at the value reached plus 0.1% (`LATE_TOLERANCE`; any move past a cap is rejected). With nothing late the deadline cap is 0; with work late, the deadlines stage's rounding (a minute of lateness) had outranked every preference and late work went in alternating half-hour slivers (M15). It ends lexicographic for wellbeing and searches like a weighted sum. In the research it matched strictly tiered annealing on wellbeing at the median and gave 2.3× better preferences.
    - `weighted` — one energy, `10⁶ D + r·W + P`, with ratio r from settings. It trades wellbeing for preferences when r is small (r = 1 made wellbeing 4× worse).
    - `strict` — anneal wellbeing with preferences off, then preferences with wellbeing capped. It is the most literal "wellbeing first" and left preferences about 3× worse.
- **Chains:** independent chains from the same start, one per idle performance core (`engine.chains`, default: performance cores − 1, at least 1). Chain c uses seed `engine.seed + c`. The best result by (D, W, P) wins, D within the same 0.1% of the least late counting as equal. In the research this was as good as parallel tempering and population annealing, and better than any single chain on 25–29 of 30 instances.
- **Tabu finish:** when the step budget is large (above `engine.tabu_after_steps`, ~2.5 M), the last 20% of steps run a tabu search over 25 candidate moves with tenure 8.

### 11.9 Budgets, cancellation and determinism

- **Step budgets, not time budgets.** A time budget makes plans depend on machine load. Budgets are proposals per chain, by flexible-item count:

| Items | Cold plan | Warm replan |
| --- | --- | --- |
| ≤ 20 | 300k | 150k |
| ≤ 60 | 800k | 300k |
| ≤ 150 | 2 M | 600k |

  At ~550k proposals per second per core, that is roughly 1.5 s cold and 0.5 s warm at 60 items. The research measured this on a loaded machine; M3 re-measures it on an idle one.
- **Cancellation:** chains check a shared flag every 50k steps. A newer snapshot sets the flag, and the worker starts the new solve as soon as the chains stop.
- **Determinism:** the same snapshot, settings version, learned-profile version, seed and step budget give the identical plan on any machine and any thread count, because each chain has its own generator and the winner is chosen by value, then by chain index.

### 11.10 The deadline fallback (`engine/cpsat_deadlines.py`)

*Not used by Friday's own plans since change 6 (24 Dec), and not shipped since 25 Dec: the tests measure the planner against it.*

A CP-SAT model of the deadlines stage only, used by 11.6 and by `what_if` when construction and repair leave lateness. Variables:

- `x[i,s]` ∈ {0,1};
- `over[i]`;
- `start[i,s]` only where chunk rules need them, defined exactly: `start ≥ x[s] − x[p]`, `start ≤ x[s]`, `start ≤ 1 − x[p]`, with p the previous slot if it is allowed for i and contiguous in time, otherwise `start = x[s]`;
- `cum[i,s]` only for dependency sources.

Constraints:

- C1: Σ_i x[i,s] ≤ 1;
- C2: amounts as W4, with `need ≤ placed + over` for fixed amounts;
- C4: locks;
- C5: day caps;
- C6: one sitting, `Σ_s start ≤ 1` and `over ∈ {0, need}`;
- C7: minimum chunk, `x[i,s+j] ≥ start[i,s]` for the slots covering `min_chunk` (and no start where they aren't contiguous and allowed); the maximum chunk the same way;
- C8: dependencies, `(N_A − P_A)·x[B,s] ≤ cum[A, s−ℓ]`.

The objective is the deadlines stage value from the compiled model (late-work prices, overflow prices and quota hinges). Solve with 8 workers, `max_time_in_seconds = engine.fallback_s` (5 s; `engine.fallback_overload_s`, 15 s, when the week is overloaded, meaning EDF already reports infeasibility or construction and repair left lateness on more than 2 items). On a warm replan of a week that isn't overloaded the limit is `engine.fallback_warm_s` (1 s): the previous plan already had its full fallback, and on the benchmark's warm instances 1 s left lateness unchanged everywhere while cutting those replans from about 7 s to 3 s (M4). Hint with the best plan so far. Only a valid plan with lower lateness replaces it. This is the one place the engine's result can depend on time; it runs only when lateness remains, and the report says so.

### 11.11 Warm replans

Start from the previous plan (construction with `base`), repair if it is late, protect what is on time, and anneal with the stage policy from `T0 = 0.01 × m` with the warm step budget, with `minimize_changes` active. Research numbers: 0.9 s median for a usable replan, with churn (hours of surviving items' work moved) equal to CP-SAT's given 30 s. The first replan after a pace switch multiplies `minimize_changes` by `pace.switch_stability` (section 17.6), and the first after a change to `rules`, `sleep`, `daily_cap`, `energy_map`, `kind_order` or `event_kinds` by 0: you asked for a different plan, and holding the old one (wellbeing outranks every preference) made a changed rule look like it did nothing (M16). The factor never applies to preferred pins, which keep their full hold; `pin_hold` (12.6) also holds them in the deadlines stage.

When the plan you have, as it stands (kept where it still may be, nothing added), scores better in the stages' order than the start made from it, one more chain (on a thread of its own) searches from it, the others still from the start, so the result is never worse than theirs alone. The start puts back what the plan had left out and repairs the result, and on a packed week that could come out worse than the plan itself; the plan you have then stood whole, so no replan could better it a block at a time (14 Nov: a half hour at 1:45am kept by every replan, with an evening beside the laundry free).

### 11.12 Solution and the evaluator

- **Solution:** `owner` per slot, the derived blocks, `over` per item, stage values, per-rule totals, chains run, steps run, the fallback's use and status, and wall time.
- **The evaluator** (`engine/evaluate.py`) is plain Python and independent of the kernel. It computes stage values and per-rule totals for any plan from section 12's definitions; `checker.py` lists every wall violation. Every plan the scheduler returns is evaluated before it is saved: a mismatch with the kernel's values, or any violation, raises (it is a bug).
- `Solution.value(var_key)` recomputes every quantity a `Lin` can reference (`x`, `over`, `start`, `cum`, `any`) from the slots alone, which is what keeps explanations exact.

### 11.13 Alternative plans and probabilities

The sampler can also run chains at a fixed temperature T from the current plan. Their samples are genuinely different plans (66–71% of work slots differed in the research), and item-on-day frequencies over 16 samples are calibrated when T matches the user's estimated answer noise (section 21). Because walls limit where a chain can go, these are probabilities over plans reachable from the current plan, not over all valid plans. They feed active questions (21.4); any user-facing use ("other ways this week could go") comes after M9.

### 11.14 Implementation notes

- The kernel is numba-compiled (`@njit(cache=True, nogil=True)`) over flat arrays only. Compile it without numba's reference-counting runtime, which makes moves 10–15× faster. Pass arrays, not tuples of arrays, to hot functions.
- Cold JIT compilation takes about a minute. The compiled cache ships with the app, and the daemon warms the kernel in the background at start.
- Chains run as threads inside the worker process (the kernel releases the GIL).
- Every new rule type must come with the kernel-vs-evaluator differential test (24.1), or "exact explanations" breaks silently.

---

## 12. Rules and rule types

### 12.1 The base class (`engine/rules/__init__.py`)

```python
class Rule:
    type: ClassVar[str]  # registry key, set by @rule_type("...")
    default_stage: ClassVar[str] = "preferences"
    applies_to: ClassVar[set[str]]  # amount kinds it can ever apply to

    class Params(BaseModel): ...

    def __init__(self, name, *, weight=1.0, stage=None, scope=None, reason=None, **params): ...
    def prepare(self, problem) -> None: ...  # once per build
    def price(self, item, slot) -> float: ...  # points per hour; also called on the overflow slot
    def forbids(self, item, slot) -> bool: ...
    def measures(self, ctx) -> Iterable[Measure]: ...
```

- `reason` is a plain sentence used in explanations ("Mondays are rest days"). It defaults to the rule's name.
- Parameters are validated by pydantic when the rule is built from settings.
- Weights and slopes must be ≥ 0.

**Scope** has these fields: `area`, `tags` (any of), `preset`, `energy`, `firmness`, `amount`, `title` (words found in the title, compared after normalization, 6.6), `subject` (a tag's name or words in the title, either), `except_preset`, `dated`, `project` and `title_regex`. Each is a value or a list, and they combine with AND. `any_of` is a list of scopes, either of which will do ("no homework or math after 9pm": a kind or a tag). A rule about "work" is everything but Routine: meals aren't work. **EventScope** has `event_kind`, `title` (words, as above) and `tags`.

**Building blocks (`engine/pwl.py`).**

- **Lin** is a linear expression over symbolic variables: `x(i,s)` (units of i in slot s), `start(i,s)`, `cum(i,s)`, `any(g,d)` and `over(i)`. A dict of variable → integer coefficient, plus a constant. One `Lin` is used three ways: `compile.py` flattens it into the kernel's sparse arrays, the deadline fallback turns it into a CP-SAT expression, and the evaluator evaluates it against a `Solution` in plain Python. Rules build every measure from `Lin`, which is what keeps the kernel, the fallback and explanations in exact agreement.
- **Measure** = `name` (unique, e.g. `deep_run@142`), `expr` (a `Lin`), `unit` (`units` or `count`), `curve`.
- **Curve** = a list of hinges, each with a direction (`above` or `below`), a threshold θ and a slope ≥ 0:

```latex
\varphi(g) = \sum_{\text{above}} \mathrm{slope}_i \max(0,\, g - \theta_i) + \sum_{\text{below}} \mathrm{slope}_i \max(0,\, \theta_i - g)
```

  Thresholds are made whole: floor for `above`, ceil for `below`. Slopes are non-negative, so every curve is convex. The sampler doesn't need convexity, but it keeps penalties monotone and the CP-SAT fallback exact.
- **Units in settings:** a value with `h` or `m` (`"3h"`) is a duration and becomes units; a bare number is a count. For `units` measures, slopes are points per hour; for `count` measures, points per count.
- **Integer costs.** A hinge's cost per unit of g is `round(weight × slope × scale)` (per hour: × 0.25 per unit), with `scale` = 100. A positive coefficient that would round to 0 becomes 1, with a logged warning. The kernel, the evaluator and the fallback all use these same integers.
- **`add_curve_penalty(model, measure, weight)`** exists only in the deadline fallback: per hinge an integer z with `z ≥ g − θ` (or `θ − g`) and cost × z in the objective.
- **BuildContext** gives rules the variable constructors (`x`, `over`, `start(i)`, `cum(i)`, `any_of(group, day)`), `busy(s)` as a `Lin`, days and weeks with their slots, `items_in(scope)`, and the Problem. Rules never see the kernel or CP-SAT.

### 12.2 Built-in rule types

Notation: `end(s)` and `start(s)` are slot times; `imp` is importance; w is weight. Prices are points per hour. Measures use hinge curves (slopes per hour for unit measures, per count for count measures).

| Type | Stage | Hook | Applies to | Charge (before × weight) |
| --- | --- | --- | --- | --- |
| `late_work` | deadlines | price | hard, fixed amount | `imp × max(0, hours(end(s) − due))`. Overflow: if due ≤ horizon end, `imp × (hours late at horizon end + overflow_extra_hours)`, else 0 |
| `quota` | deadlines | measure | items with quotas | Per week in the horizon: progress this week + placed this week, below the quota; slope 1/h |
| `late_night` | wellbeing | price | all | `a × max(0, min(τ, B) − G) + b × m × max(0, τ − B)`: τ = slot end in local hours, G = `gradient_start`, B = that night's bedtime, m = the night's sleep-debt multiplier (12.3). Gentle before bedtime, steep in the margin. Plus `morning` (2) points per hour in the first `morning_min` (60) after waking |
| `deep_run` | wellbeing | measure | scope (default energy deep; the reference rule adds light, so a reading doesn't run five hours either) | For every window of K+1 consecutive units with enough allowed in-scope slots: in-scope units placed, above K; slope 1/h |
| `reserve` | wellbeing | measure | all | Per matching day: units busy inside the window, above (free units in the window − `free`); slope 1/h. Time a fixed event or a lock takes isn’t free, and today keeps only what’s left to keep, less the window’s free time you’ve already had |
| `daily_load` | wellbeing | measure | scope | Per day: in-scope units, above `threshold`, today's with what's done today; slope 1/h (a soft cap below the hard cap) |
| `even_load` | wellbeing (the reference rule sets preferences, M15) | measure | scope (default firmness hard) | Per day: in-scope units, above E = max(⌈H / n⌉, `floor`), where H is the remaining in-scope work due inside the horizon, n the days before its latest due that have free time, and `floor` (3 h, one long sitting) keeps a light day from being evened out into scraps; slope 1/h. Its weight comes from the spread dial |
| `time_preference` | preferences | price, forbids | scope | A slot matches if its weekday is in `days` (or not in `days_except`; default every day) and, when `start`/`end` are given, its local start is in [start, end), which may wrap midnight. With `other_days`, every slot of the other weekdays matches too ("groceries on sunday afternoons": then, not on Monday). A matching slot costs `price`, or is removed if `price = FORBID`. Covers rest days, preferred days and disliked hours |
| `energy` | preferences | price | scope (default energy deep) | `energy_map[weekday][local time bucket]` (points/h; from settings or the learned profile) |
| `soft_late` | preferences | price | soft, fixed amount | As `late_work`, for soft deadlines |
| `finish_early` | preferences | price | scope (`except_preset` leaves kinds out) | Finish L = `days` before due: `min(L, max(0, days(end(s) − (due − L))))`. The overflow slot uses the same formula at the horizon end. On by default (a day, exam prep excepted, M15): with nothing else to choose between free hours, homework landed on its due evening |
| `room_to_run_over` | preferences | price | | Built by the planner for hard work with a length Friday decided (6.6; `spare_of`): `spare` = the most its range says, less what's planned, less as more is done. Price `max(0, spare − room(s)) / spare`, `room(s)` the units after s and before its due it could still be worked (awake, no event, no lock of another's). Weight 2, exam prep excepted. The plan has it done early enough for a slow one, and nothing is late for it (24 Dec) |
| `unscheduled` | preferences | price (overflow only) | fixed amount, no hard due inside the horizon, no due after it | `base × imp` per overflow hour. Without it, work with no deadline would never be placed. Work due after the horizon is paced by the allocator's quotas instead (13.3) |
| `after_event` | preferences | price | scope | Pulls items to start right after matching fixed items (`events`: an EventScope). Reference time E per day: the end (with buffer) of the day's last match (`measure_from = last`), or of the most recent match before the slot (`any`). A slot at or after E costs `min(cap, slope × hours(start(s) − E))`; before E it costs `cap`. Days with no match: `on_days_without = ignore` (free) or `cap` |
| `buffer` | wellbeing | measure | scope | Breathing room (M11): per slot s and buffer size b (an item's b is the largest of `minutes`, `by_area[area]` and `by_preset[preset]`), g = b × (an in-scope chunk starts at s) + units busy in the b units just before s (flexible work, plus fixed events as constants; the window follows contiguous time, across the day start); above b, slope 1/h. Nothing when b = 0 |
| `chunk_cost` | preferences | measure | split, chunk_cost > 0 | Σ starts, above 1; slope `chunk_cost × size_hours` per extra chunk |
| `spread` | preferences | measure | scope (none: nothing) | Per in-scope item and day: units placed, above ⌈remaining / available days⌉; slope 1/h. From a rule you write ("spread my essays over several days") |
| `cluster` | preferences | measure | scope (none: nothing) | Per in-scope item, days used (`any_of` per day), above 1; slope `per_day` per extra day. From a rule you write ("keep problem sets on few days") |
| `batch_by_day` | preferences | measure | scope, grouped `by` area or preset | Per group and day, a helper `y[g,d] ≥ x[i,s]` for every in-scope item of the group and slot of the day. Measure = Σ_d y[g,d]: each extra day a group spreads across costs the weight |
| `target_shortfall` | preferences | measure | target | h = progress + placed in the window. `curve` lists below-hinges at fractions of T′ (target + carry; scaled by the share of the window inside the horizon when the window runs past it, counted from the window's start or the day you made it, never from now; days of another pace count for more or less, as that pace grows a goal), slopes per hour. Decreasing slopes make the first hours count most. Hours beyond T′ cost a hair (0.2 an hour; 24 Dec), so none are planned for nothing |
| `elastic_shortfall` | preferences (the reference rules add a second one, `elastic_minimum`, in wellbeing with `gentle` 0, M16) | measure | elastic | Placed + progress: below `min` slope `steep`, below `ideal` slope `gentle`. A meal below its minimum is a skipped meal (wellbeing); its ideal length stays a preference |
| `open_value` | preferences | measure | open | Per item and day: placed + that day's progress, below-hinges at fractions of the daily ceiling (default curve `[[0.5, 1], [1.0, 0.5]]`). So the first hours of a day are worth the most and later ones less. Slopes × the growth dial |
| `minimize_changes` | preferences (the reference rule sets wellbeing: among preferences, any wellbeing gain outweighed keeping the plan, and replans reshuffled hours of work for nothing) | measure | non-tentative, non-open | Units of the current plan given up: Σ over current ∩ allowed of (1 − x). Slope 1 point per hour; preferred-pin units use `preferred_multiplier`. Past or removed slots are ignored. A trade, not a guarantee. The planner splits it (29 Oct): work with a due, and pinned or timed time, stays in the rule's stage (`which = dated`); the rest of undated work's place is weighed among preferences (`which = undated`), so dated work takes that time first |
| `late_tasks` | deadlines | price | hard, fixed amount | On top of `late_work`: a fixed cost for each hard task late at all (`hours`, in hours late of one unit), and h² / `square_hours` per unit for h hours late, so one task very late costs more than several a little. Work left unplaced counts as late. **Late whatever the plan** (`engine/late_anyway.py`, 25 Dec): work whose soonest finish, with everything else out of its way, is past its due counts a tenth of its lateness here and in `late_work` while other work can still be on time, and less the longer it's been late (one share for all of it, so its own order stays), so none of it makes that work late. Not work that's pointless once late: it isn't late but short |
| `same_course` | preferences | measure | scope | Each time work goes straight on from one course to another costs one count (8 Nov: one course for a stretch). A free slot or an event between them isn't going straight on |

**More rule types**, each documented in its class (`engine/rules/prices.py`, `measures.py`): `before_event` (no work after a time the night before an event), `close_to_due` (prep as close to its exam as possible), `fit_gaps` (short tasks in short gaps), `runs_while_working` (things that run by themselves, started only where you'll be there), `skippable` (optional events: work there costs, so their time is used only when work would otherwise be late), `sleep_min` (12.3), and the ones the planner adds itself (12.6): `pin_hold`, `meal_window`, `travel_kept`, `pacing`, `break_days`.

**Dials.** Where a dial affects a rule (section 17.6), the rule multiplies its weight or threshold by the day's factor from `problem.scales[day]`. Measures that span several days use each day's own factor for that day's part. A factor of 0 switches the rule off for that day.

**Learned multipliers.** Every soft rule's weight is multiplied by its learned multiplier θ_r (default 1, section 21). Hard-deadline rules (`late_work`, `quota`) are never learned. Dials and multipliers combine: effective weight = weight × θ_r × the day's dial factor.

**How open items find their place.** An open item's first hour in a day is worth 1.5 points at the default growth (1 + 0.5 from the curve), and later hours 0.5. Keeping reserve free is worth 2 points an hour. So at Normal pace a side project fills free time outside the reserve. At Push pace (growth 2, rest 0.5) its first hours are worth 3, more than the reserve's 1, so it starts using evenings. At Easy pace (growth 0) it isn't placed at all. These numbers are starting values to tune in real use.

### 12.3 Sleep

Sleep is a setting, not an item: per-weekday bedtime, wake and margin, plus day overrides. The protected core (bedtime + margin → wake) is pruned for every item, and `late_night` prices the evening gradient and the margin.

**Sleep debt.** For night n, D_n is the hours of recorded progress inside the margins of the previous three nights. The night's multiplier is m_n = 1 + `debt_factor` × D_n (default `debt_factor` 0.5). D_n only uses past nights, so m_n is a constant when the model is built, and prices stay linear. Short sleep last night makes working into the margin tonight more expensive.

**An early event wakes you only when you're going** (14 Nov, "Give the sleep back"): an event before you'd be up and ready moves that morning's wake to it (and the night's sleep counts back from there) when it holds its time: one that isn't optional, or an optional one you said you're going to (`event_keep`). An optional one you haven't chosen leaves the night and the morning as usual: its time before you'd be up is your sleep, its night-before rule doesn't hold, and the plan says to skip it, or to say you're going. Whether you go is never read from the plan, so the nights a plan is made on don't depend on what it plans.

**A night's hours of sleep** (`sleep_min`, "At least 7 h of sleep a night"): the `hours` before each wake, and the evening's learned wind-down before them, are kept for sleep. With a price, the sleep a night loses is what costs: from when you'd be asleep to the end of the night's last work there, empty time between included (one `any` group per kept slot: any work at or after it that night; an event's own time isn't work's to pay for). Work straight on into the kept hours costs what its hours do, as when each worked quarter hour was priced; a quarter hour at 1:45am after work that ended at midnight now costs the hour and three quarters between as well (14 Nov), so the rest of a broken night isn't free. `forbid` keeps work out of the kept hours.

### 12.4 Reference rules (the defaults shipped in settings)

```toml
rules = [
  { type = "late_work",         name = "late_work",         weight = 10,  params = { overflow_extra_hours = 48 } },
  { type = "late_tasks",        name = "late_tasks",        weight = 10,  params = { hours = 48, square_hours = 96 } },
  { type = "quota",             name = "quota",             weight = 3 },
  { type = "late_night",        name = "late_night",                      scope = { except_preset = ["Routine"] }, params = { gradient_start = "22:00", a = 2, b = 20, debt_factor = 0.5 } },
  { type = "deep_run",          name = "deep_run",          weight = 4,   scope = { energy = ["deep", "light"] }, params = { threshold = "3h" } },
  { type = "reserve",           name = "weekday_evenings",  weight = 2,   scope = { except_preset = ["Routine"] }, params = { days_except = ["sat", "sun"], start = "18:00", end = "23:00", free = "2h" } },
  { type = "reserve",           name = "weekends",          weight = 2,   scope = { except_preset = ["Routine"] }, params = { days = ["sat", "sun"], start = "10:00", end = "23:00", free = "4h" } },
  { type = "daily_load",        name = "daily_load",        weight = 5,   scope = { except_preset = ["Routine"] }, params = { threshold = "8h" } },
  { type = "even_load",         name = "even_load",         weight = 1,   stage = "preferences" },
  { type = "energy",            name = "energy",            weight = 1 },
  { type = "soft_late",         name = "soft_late",         weight = 3 },
  { type = "unscheduled",       name = "unscheduled",       weight = 0.5, params = { base = 1 } },
  { type = "chunk_cost",        name = "chunk_cost",        weight = 10 },
  { type = "buffer",            name = "buffer",            weight = 3,   params = { minutes = "0m", by_area = {}, by_preset = {} } },
  { type = "spread",            name = "exam_prep_spread",  weight = 3,   scope = { preset = ["Exam prep"] } },
  { type = "same_course",       name = "same_course",       weight = 2 },
  { type = "target_shortfall",  name = "target_shortfall",                params = { curve = [[0.4, 8], [1.0, 3]] } },
  { type = "elastic_shortfall", name = "elastic_shortfall",               params = { steep = 20, gentle = 2 } },
  { type = "elastic_shortfall", name = "elastic_minimum",                 stage = "wellbeing", params = { steep = 20, gentle = 0 } },
  { type = "open_value",        name = "open_value",                      params = { curve = [[0.5, 1], [1.0, 0.5]] } },
  { type = "finish_early",      name = "finish_early",      weight = 1,   scope = { except_preset = ["Exam prep"] }, params = { days = 1 } },
  { type = "minimize_changes",  name = "minimize_changes",  weight = 1,   stage = "wellbeing", params = { preferred_multiplier = 10 } },
]
```

Free time that is all of it (Setup's "All of it": 5 h or more of a weekday evening, 13 h or more of a weekend day, with the hours above) follows your own hours instead: from when the evening starts, or from getting up, to bedtime (`planner/free_time.py`).

This is `REFERENCE_RULES` in `core/settings.py`. Personal examples (rest day, area days, after-class habits) are added through the Rules page (17.5), not shipped as defaults.

### 12.5 Adding a rule type

The procedure:

1. Pick the hook.
2. Write the class with `Params`.
3. Register it.
4. Test it: zero when untriggered, an exact hand-computed value, avoidance when a free alternative exists, and a grid crossing the zone boundary.
5. Benchmark it.

Every new type also gets the kernel-vs-evaluator differential test (24.1). Anything non-convex needs a design discussion first.

### 12.6 Rules the planner adds, and planner-level rules

`planner/build.py` adds rules of its own beside yours on every build:

- **`pin_hold`** (deadlines stage, 100 points an hour): each hour of a preferred pin's time given up costs, so a later evening or a heavy day never moves a pin, and only work that would be late does (27 Oct: pinned time kept moving). `minimize_changes` still holds pins too (×`preferred_multiplier`).
- **`meal_window`** (wellbeing): a meal may reach up to 2 hours outside its window only on a day events leave no room in it, priced the further out it goes.
- **`travel_kept`**: beside a rule that keeps time from work ("Never skip lunch or dinner"), the time to get there and back, in that rule's stage.
- **`pacing`**: a project's pace you set, held day by day (preferences, weight 2).
- **`break_days`**: a break pauses the tasks of its tags on its days.

Some rule types are read by the planner rather than compiled into the kernel (`PLANNER_RULES`: `travel`, `meal_learned`, `late_cutoff`, `exam_focus`, `even_cut`). With two settings, they decide what may be late, and how late:

- **Pointless once late** (`pointless_late`; an item's own `expires` wins): work that's no use after its due is never planned after it: its window is hard (`window_is_hard`, W2). By default that's Exam prep, which is useless after its exam; prep due before its exam stays open, and is planned, until the exam starts (`planner/prep.py`, 24 Dec).
- **Fading once late** (`fading_late`, for the kinds and titles you name): an overdue item's importance halves every `half_life_days` (3) it is late, so a reading a week late gives way to work still on time. Pointless once late wins over it.
- **`late_cutoff`**: late work's last chance ("if math homework is overdue, it must be done before Sunday"); past that day it isn't planned at all, and it and what waits for it say why.
- **`exam_focus`** (off until you add it): in the days before an exam, other courses' work due after it waits until the exam is over, when there's time enough after it.
- **`even_cut`** (a rule you add): when exam prep doesn't all fit, it is cut as evenly as the exams' days allow, max-min fair: earliest exam first, the exams still to share take the largest common share that fits before each of them; where that's tightest those exams keep it, and the ones after share what's left. Exams that share their days get the same share, an exam with room of its own isn't cut to an earlier one's, and an exam already begun takes nothing. Time you put on the calendar yourself is never cut (`planner/even_cut.py`).

---

## 13. Allocator and pacing (`engine/allocator.py`)

The allocator decides, at day resolution, how much of each item happens on which day over the next `allocator_weeks`. It then hands the scheduler weekly quotas for the items that would otherwise get no pressure.

### 13.1 Inputs

- **Days 0 … A−1**, each with a capacity in units: `floor(utilization × free_units_d)`, capped at the day cap.
    - `free_units_d` is the day's units minus blocking fixed items (known from materialized occurrences), the sleep core, and the free hours that reserve rules keep.
    - `utilization` defaults to 0.8 and is multiplied by the day's capacity factor (17.6), capped at 0.95.
    - Elastic items' ideal amounts are subtracted from their days' capacity.
    - Target items reserve what's left of their weekly target (× the growth factor, less what's done) spread evenly over the window's days left, rounded over the week rather than each day.
    - Open items reserve nothing. They only use time left over, which is the point.
    - Days beyond the current pace period use the default pace's dials.
- **Items:** every todo flexible item with a fixed amount and remaining > 0. Each has remaining units, release day, due day (if any), firmness, importance, pacing curve (from the preset; default `linear` for Project, `none` otherwise), and dependencies.

### 13.2 Model

A linear program, solved with HiGHS as scipy carries it (`engine/linear.py`), which is there in a browser too (25 Dec: until then through OR-Tools; 200 made-up allocations and one shaped like a user's came out the same, scores and shares). On a user's 103 tasks HiGHS took half GLOP's time to the same scores (20 Nov). Units per day are continuous; quotas are rounded at the end. A day-level forecast doesn't need integer units, and an earlier CP-SAT model with one worker missed the 1 s target on a quarter of the benchmark instances and sometimes found no solution at all (M4).

- `y[i,d]` ≥ 0 units, for days from the item's first allowed day onward, on days with capacity and not forbidden for it by a whole-day `time_preference`. Hard-due items may run past due (late days are priced).
- `over_i` ≥ 0.
- Σ_i y[i,d] ≤ cap_d.
- Σ_d y[i,d] + over_i = remaining_i.
- **Dependencies** are kept outside the LP, so it stays an LP:
    - A dependent item's first allowed day is the day after its source has `required` units allocated, plus the lag in whole days. The LP is solved again until no first day moves (each round can only move days later, so this ends).
    - A dependency source gets an *effective due day*: the dependent's due day, minus the lag, minus the days the dependent needs at a typical day's capacity. Work after the effective due day is priced in stage 2, so sources finish early enough for their dependents.
- **Stage 1 (lateness):** Σ_i imp × (units on days after due × days late), plus overflow priced as imp × (A − due day + 2) if due ≤ day A−1. Only hard items count here.
- **Stage 2 (pacing and shape),** with stage 1's value as a constraint:
    - Pacing hinges at every seventh day boundary b: `deficit = p_i(b) × total_i − (P_i + Σ_{d<b} y[i,d])`, below 0 free, slope `pacing_weight` per hour.
    - Work after the (effective) due day: importance per hour per day late. This is what keeps soft-due work and dependency sources on time.
    - Whole-day prices from rules that expose `day_price(date)`. `time_preference` with no time window implements it as price × hours, and as a ban when its price is `forbid`.
    - Overflow at a price above any placement, so work is left unallocated only when it doesn't fit.
    - **The tie-break leans late:** −d per unit for items with a due date, +d for items without one. Work is placed as late as its due date and pacing line allow, so a far deadline doesn't front-load this week. With a pacing curve that means "on the line"; without one, "by the due date". Items with no due date go as early as possible.

**Pacing curve:** `p(τ) = ((τ − r) / (D − r))^k`, with k = 1 (`linear`), 0.7 (`front`) or 1.5 (`back`). r is the release (else the item's creation, else now), D is the due date, and the result is clipped to [0, 1]. "Half a four-week project in the first two weeks" is the linear line. The curve comes from the preset (`linear` for Project, `none` otherwise).

### 13.3 Output

`Allocation`: units per item and day, plus `quota[i][week]` = Σ y[i,d] over the days of that week that lie inside the scheduler horizon, rounded. A quota is always one the plan can meet: a one-sitting item has its whole need in one week (the first by whose end half of it is allocated) or no quota, an item's quotas never add up to more than its need, and what waits has none before the week its sources' quotas finish in. Quotas are only passed for items whose due is beyond the horizon end; items due inside it are already handled by `late_work`. Those same items are left out of `unscheduled` (12.2): the quota is what places them, so the scheduler doesn't pull all of a far deadline into the horizon. Their amount in the scheduler is capped at their quotas, or the time you gave them yourself (a pin, a drag, the running timer) when that's more (at least one minimum chunk when there is a quota, else 0): placing more cost nothing either way, so stray half hours of readings due three weeks later turned up in the plan (M15).

The allocator's day totals are shown in the weekly view as "planned load" for weeks 3–12.

---

## 14. Executor (`engine/executor.py`)

Pure functions over a light input: now, the free-time intervals, and the hard-deadline jobs. No solver is involved.

### 14.1 Inputs

- **Free time:** the intervals from now until the latest hard due (past the scheduler's horizon when a due is further away). It excludes blocking fixed items with buffers, sleep cores, and every locked pin; a job's own locked minutes before its due count as work already placed, so its EDF length is what's left after them.
- **Daily caps are ignored here**, so the check is slightly optimistic. The scheduler still enforces caps.
- **Jobs:** every todo item with `firmness = hard`, a due time and remaining minutes > 0, plus its release. Minimum chunks are ignored, since splitting is assumed free. This is noted wherever slack is shown.

### 14.2 Feasibility: earliest-deadline-first

The jobs are simulated over free time. At each moment, the released, unfinished job with the earliest due runs. Ties go to higher importance, then lower id.

For one worker, splittable jobs and release times, this order is optimal for maximum lateness. So it is an **exact** feasibility test, not a heuristic. Output: each job's finish time, and `L_max` = the largest finish − due (≤ 0 means feasible).

### 14.3 Latest starts and slack

The same simulation runs **backwards** from the latest due. In reversed time, due dates act as release times and the job with the latest original release runs first. This gives an as-late-as-possible schedule.

- An item's **latest start** `L_i` is the start of its earliest piece in that schedule.
- **Slack** = `L_i − now`, in wall time. It is also reported as free minutes between now and `L_i`.
- If the jobs are infeasible, slack is negative for the jobs that cause it.

This latest start is conservative: it assumes every other job is also left as late as possible. That is the safe direction for warnings.

### 14.4 Safe swaps

**Candidates** are todo flexible items that:
- have remaining > 0 (open items qualify until today's ceiling is reached, unless today's growth factor is 0);
- are released;
- have their dependencies satisfied by recorded progress;
- are not forbidden at the current slot by pruning (fixed items, sleep core, `FORBID` rules).

For each candidate c, take Δ = `min(remaining_c, swap_run_min (30), time until the next blocking fixed item)`. Remove [now, now + Δ] from free time, and reduce c's remaining if c is itself a job. Re-run EDF. c is **safe** if every job j left keeps its deadline or ends no later past it than before: `finish_after(j) − due(j) ≤ max(0, finish_before(j) − due(j))`. (24 Dec: it was the worst lateness, `L_max`, which work already overdue decides, so any other job could be made late.)

**Ranking:**
1. The sum of c's wellbeing and preferences prices at the current slot, using the same rule objects. Cheapest first.
2. c's next planned start in the current plan, soonest first.
3. Slack, smallest first.

The top `swap_count` (3) are returned, excluding the currently planned item.

### 14.5 Now

`now()` returns:

- **current:** the running timer's item (until its own block ends, or what's left of it, stopped by the next class), else the planned block covering now, else the class or event you're in (`fixed`), else "free time". Blocks are matched by their real times, not the grid's: the grid starts at the next quarter hour, so a block begun at 8:00am had "not started" at 8:03am (M16);
- **next:** the next block or class, whichever is first (a class used to be skipped: "free until 3:45pm" past a 1:25pm discussion);
- **safe swaps;**
- **alerts:** items whose slack is under `executor.soon_hours` (24 h, "start by …"), under `executor.notify_minutes` (120), or negative ("triage");
- **fits:** for the gap until the next block or blocking fixed item, the safe items whose minimum chunk fits (for a one-sitting item, all of what's left), ranked as above.

### 14.6 Provisional placement

After a schedule-affecting command has answered, the placer process (`server/placer.py`, 3.3) runs this; changes since the saved plan are placed together:

1. Take the current plan, removed items' blocks gone; changed items keep their blocks where still allowed.
2. Apply pins.
3. Place what the changed and new items are missing in EDF order into the earliest free, allowed slots, splitting at its minimum chunk. Work due after the plan's days shows as what it had, or one sitting, as its weekly share isn't known yet. Nothing else is placed: placing every item's unplanned remainder painted next week's homework into today as ghosts on every command (M16). Open items wait for the solve.

This is construction (11.6) with the previous plan as its base, on the problem with its rules left out, since construction only checks walls. Elastic and target items are kept from the previous plan but not added. The result is flagged `provisional`, never saved as a plan, kept for the plan view and drawn there until the scheduler's plan replaces it, within seconds.

---

## 15. Planner

### 15.1 Snapshot (`planner/snapshot.py`)

`take_snapshot(conn, now_utc, user_id) -> Snapshot` reads, in one read transaction:

- todo items relevant to the allocator horizon, their dependencies and pins;
- progress and timer;
- fixed occurrences in range, and day overrides;
- the resolved settings and their version;
- the pace periods overlapping the allocator horizon, and the saved paces;
- the current plan's blocks;
- the generation number.

The snapshot is frozen and picklable. Everything the engine needs comes from it, so replans are reproducible from a saved snapshot. When a solve fails, its snapshot is saved to `data_dir/snapshots/generation-<n>.pickle` for replay (`server/worker.py`).

### 15.2 Build (`planner/build.py`)

Steps:

1. Build the grid, nights (with debt multipliers), caps and blocked slots (fixed items with buffers). Resolve each planning day's dials (the period covering the day's start, else the default pace) and turn them into that day's `DayScales` with `core/pace.py`.
2. Compute remaining work per item (section 8). Items with remaining ≤ 0 are awaiting confirmation and are not scheduled. Tentative items whose window ended are also awaiting.
3. Turn pins into locked and preferred slots. Run the **lock checks**, which make contradictory pins impossible before any solve:
    - overlapping locks → the more recently created one wins and the older becomes preferred;
    - a lock over a fixed item → preferred;
    - locks exceeding remaining work → remaining raised;
    - locks exceeding a day cap → cap raised;
    - a one-sitting lock that can't grow to the full length → preferred.
4. Hold the running timer's item at now for `timer_hold_min`, without a pin (section 8 rule 2).
5. Convert dependencies on fixed items into release or due times. What a locked item waits for is due by its lock, and what that waits for by the latest it can start, back along the waits in topological order (not the waits Friday adds itself: short term before long term, parts of a set). What waits for work that runs by itself waits until it's over, started or not.
6. Prune (11.2).
7. Build the allocator input, then (after the allocator solves) attach quotas.
8. Instantiate rules from settings, including plugin types, and add the planner's own (12.6). A rule whose type isn't known (a plugin that didn't load) is off, and the plan report says so.

Every repair becomes a notice in the plan report.

### 15.3 Replan

1. Snapshot at generation g, then send it to the worker.
2. In the worker: build, allocate, schedule.
3. Back in the API process, assemble:
    - Blocks are runs of slots, cut at pin boundaries so pinned blocks stay whole.
    - Each block gets its per-rule cost (`explain.block_costs`): prices summed over its slots, and each measure's cost split evenly among the blocks whose slots appear in its expression. Measures that touch no block are reported as `other`.
    - The report holds stage values, rule totals (whole plan and per day), each block's cost by rule, overflow per item, notices (a lock that had to give, events that overlap: "CHEM Prelim 2 and CHEM 2091 Lab overlap on Thu, Oct 22 at 7:30pm") and conflicts, the change list, solve status and times, plus `allocation_summary`, `quotas`, `slack` and `pace` (the dials per day, and **pace notices**: days where hard deadlines force more work than the day's dial-adjusted `daily_load` threshold, e.g. "Easy pace can't keep Fri under 4.8 h: PS5 and Lab report are due"; each links to triage).
    - The **change list** compares against the previous current plan's future blocks. Moves of open items aren't listed: they fill whatever is left, so they move often and it isn't news. Inputs come from the `command_log` rows since the previous plan, with their actors ("mcp:assistant moved Gym").
4. **Lock conflicts** (`planner/service.py` `lock_conflicts`): only if locked pins exist and work other than the locked item is late. Run a quick `what_if` with every lock turned into a preferred pin. If lateness drops by more than `lock_conflict_tolerance` (1 point), find the responsible pins with one quick `what_if` per locked pin (at most 10: of those before the late work is done, the longest), freeing only that pin. A lock that makes other work a quarter hour later or more goes in the plan's report as a conflict. The plan is saved as current all the same, keeping your locks: nothing waits on you (since 27 Oct; before then the plan was saved as `waiting`). The conflict is a question in the Inbox, e.g. *"Locked Gym Thu 6pm makes PS4 1.5 h late"*: `resolve` lets the locks you list move (they become preferred pins) and replans; `lock_keep` keeps them, asked again only if the work gets an hour later.

**`what_if(snapshot, change)`** returns `{item: extra late hours}`: it runs construction, repair and (only if lateness remains) the deadline fallback before and after applying `change` to the problem in memory, and writes nothing. Without the fallback it takes milliseconds. Lock checks, shoves and triage use it.
5. Save it as current unless a plan from a newer generation is already saved. Publish `plan.changed`.

### 15.4 Shove

A **shove** clears a range of time for you: half an hour to eat, an afternoon, or whole days off. It is a fixed item with `event_kind = 'shove'`, titled "Shoved".

- **Ways to give the range:** a length from now (`30m`, `1h`), a time range (`12:00-13:30`), the rest of today (`rest`), or one or more whole days (`day fri`). A whole day runs from `day_start` to the next; if it is today, it starts now. Several days make one shove per day.
- **Exact times.** The range is kept to the minute; any slot it touches is blocked.
- **Work in progress.** A block running at the start is cut there. The part before counts as progress under the usual rules (section 8), and the rest is planned again.

Steps:

1. **The executor answers first.** If EDF stays feasible with the range removed and the current plan has no late work, the shove is created at once and a replan follows.
2. Otherwise `what_if` runs, with the fallback (milliseconds, or up to `engine.fallback_s` if the fallback is needed). If nothing gets later, the shove is created: *"Cleared today 12:10–1:10pm"*, and the replan's change list says what moved.
3. If something would get later, nothing changes yet. Friday returns the **must-do list** (each item, its extra late hours, and the hours it had planned in the range), and you choose by sending `shove` again with `decision`:
    - **`shove_anyway`:** create the shove and accept the lateness;
    - **`keep_must_dos`:** lock the must-do items' planned blocks inside the range, shove the remaining gaps, and replan;
    - **`cancel`:** nothing changes.

Nothing is stored between the two calls: `decision` is part of the command's input (`ask` by default), so the second call checks again. `unshove` removes the most recent shove (or a given one); `undo` works too.

A shove that matches an open tentative item ("Is this Store run?") was designed but isn't built: `planner.tentative_match_min` is read by nothing yet.

### 15.5 Worker and debounce (`server/worker.py`)

- Schedule-affecting commands set `replan_at = now + debounce_s` (3 s); each new one resets it.
- The worker plans one snapshot at a time. Chains run as threads inside it (11.8). When a newer generation is waiting, the worker sets the cancel flag; chains stop within 50k steps (well under 0.1 s) and the newer snapshot starts. Only a CP-SAT fallback in progress is stopped through OR-Tools' stop callback.
- The worker warms the numba kernel from its on-disk cache at start, so the first plan doesn't pay compilation.
- A worker that crashes is restarted and the snapshot retried once.

### 15.6 Replans as time passes

- `tick` (every `jobs.tick_replan_min`, 15 min): a warm replan if a block boundary has passed since the last plan.
- `nightly` (`jobs.nightly_replan_at`, 3:30am): end-of-day assumptions for the previous planning day, series materialization, a refit of the energy map, a backup, then a cold full replan.

---

## 16. Explanations and triage

| Query | Answers | Cost |
| --- | --- | --- |
| `why(block)` | Per-rule cost, total, what shaped it (pins, an adjacent fixed item and its buffer, sleep, the cap, a dependency, a quota), and **one plain sentence** | Instant (stored) |
| `why_not(block, start?)` | Relocates the block in a scratch copy of the plan: to `start`, or to the cheapest valid place. If the move would break a wall, the answer is that wall ("Locked: Gym", "Past its due"). Otherwise it returns the exact per-rule energy difference, top three rules first. With `resolve=true` it also re-anneals with the block's slots forbidden and reports what else would move | Instant; a warm run with `resolve` |
| `changes(plan)` | Inputs with actors, added / moved / removed, rule totals before → after, notices, conflicts | Instant |
| `preview_weights(weights, off)` | A warm scheduler run with changed weights or rules switched off, returned as a change list with rule totals before and after; saves nothing | One warm run (~1 s) |
| `rule_totals(plan, day?)` | Per rule | Instant |
| `triage()` | Options when hard work is late or overflowing | Several `what_if` runs |

**The plain sentence** is built from four parts, in this order:
1. deadline context: "Due Tue 11:59pm; 2 days of slack";
2. pins: "You pinned it here";
3. the two largest non-zero rule costs, using each rule's `reason`: "Avoids late night (−); costs 1.0 for chunking";
4. the first shaping constraint: "Starts right after CS 1110 + 10 min."

When the day's pace isn't the default, it adds one more part: "Easy pace: today's soft limit is 4.8 h."

It never claims a single cause.

**Triage** (`planner/views.py`). When hard-deadline work is late or overflowing, candidate actions for the latest item are tested with a quick `what_if`, one after another (up to 12, plus events you could skip):

- extend its due by 1 day, then by 3 days (not for work that's pointless once late);
- an hour more awake: to bed an hour later tonight, or up an hour earlier tomorrow;
- make locked pins preferred;
- shorten meals and routines to their minimum;
- drop one of up to 3 competing items with lower importance, or give one due before it a day more;
- skip an upcoming event, as the AI rated how much each needs attending (`commands/rating.py`); events you said you go to are offered only when the late work is pointless once late.

The result is a ranked list of (action, late hours saved, side effects), shown as a decision in the Inbox. Applying one uses ordinary commands: `edit`, `pin`, `resolve`, `day_override`, `drop`; or leave the work late with `late_accept`.

---

## 17. Settings and preferences

### 17.1 Storage

- Settings are rows in `settings`: key → JSON value, with a version number.
- Each key has a pydantic model in `core/settings.py` with defaults.
- `settings_set` validates the value, bumps the version and records the change in `command_log`, so settings changes are undoable.
- Every plan records the settings version it used.

### 17.2 Keys

| Key | Contents (defaults) |
| --- | --- |
| `time` | timezone, day_start "04:00", week_start "mon", horizon_days 14, fine_days 7, allocator_weeks 12, materialize_days 120 |
| `engine` | stage_policy "lexpolish" (or "weighted", "strict"), weighted_ratio 1000, stage_weights (10⁶, 1000, 1), seed 0, chains (performance cores − 1), step budgets by size (11.9), warm_t0 0.01, t0 0.1, t1 0.003, tabu_after_steps 2.5 M, repair_steps 400k, fallback_threshold 60, fallback_s 5, fallback_overload_s 15, fallback_overload_warm_s 5, fallback_warm_s 1, fallback_workers 8, move weights (11.7), scale 100 |
| `planner` | debounce_s 3, cancel_after_s 1, assume_unreviewed "done", timer_hold_min 30, shortest_sitting_min 5, lock_conflict_tolerance 1, tentative_match_min 30 (read by nothing yet, 15.4), utilization 0.8, pacing_weight 2 |
| `executor` | swap_run_min 30, swap_count 3, soon_hours 24, notify_minutes 120 |
| `sleep` | per weekday bedtime, wake, margin (set at first run) |
| `daily_cap` | hours per weekday (default 10) |
| `event_kinds` | name → buffers before and after (class 10/10, meeting 5/5, exam 15/0, shove 0/0, other 0/0) |
| `presets` | name → facet defaults (section 6.2) |
| `rules` | list of {type, name, weight, stage?, scope?, reason?, params} |
| `templates` | name → ordered steps {title, share, preset?} for projects (Essay: Outline 0.15, Draft 0.5, Revise 0.35; Presentation: Research 0.4, Slides 0.4, Rehearse 0.2). `template_apply` makes a project with one child per step, each after the one before, and every step but the last aims (a soft due, end of day) to be done when its share of the time to the project's due has passed, so an essay is outlined this week rather than in its last three days (M15); `template_save` saves a project's children as one |
| `paces` | name → dials (Normal, Easy, Push; section 17.6) |
| `pace` | default "Normal", weekly {} (weekday → pace, every week; a pace picked for some dates, the default too, comes before it), switch_stability 0.2 |
| `energy_map` | 7 × 48 half-hour cells, points per hour (default all 0) |
| `learn` | weights "suggest" (off / suggest / auto), durations "suggest", energy "suggest" (21.7), drag_weight 3, prior_sd 1, theta_min 0.02, answer_scale 0.05, state_inference "off", state_gate_nats 2, proposals "ask" (off / ask), proposal_from_week 6, proposal_every_weeks 2, proposal_min_gain 0.114, proposal_min_comparisons 40, questions_per_day 3, questions_per_week 15, query_stop_disagreement 0.2 (section 21) |
| `text` | abbreviations, numbered words, stopwords (section 6.6) |
| `estimate` | window_days 365, area_bonus 0.2, min_similarity 0.5, k 5, min_samples 3, bias_window 20, bias_min_samples 5, bias_threshold 1.15, bias_consistency 0.7 (section 6.6) |
| `notify` | app_url (where your phone reaches Friday, for the links in the Friday calendar's events), morning_brief true. What else it held went with notifications (section 20) |
| `jobs` | nightly_replan_at "03:30", tick_replan_min 15, backup_keep 14 |
| `server` | port 8765, data_dir "~/.local/share/friday", log_level "info", allow_plugins true |

The full list is `SETTINGS_TYPES` in `core/settings.py`, with the outside world's keys from `core/integrations.py`. Beyond the table: `clock` (12-hour by default), `kind_order`, `short_term_first`, `school`, `mac_plan`, `sleep_tracking`, `meal_tracking`, `phone`, `updates`, `notes` (22.5), `categories`, `busy`, `pointless_late` and `fading_late` (12.6), `sittings`, `calendar_look`, `breaks`, `todo_view`, `exam_focus_each`, and `llm`, `claude`, `google`, `gcal`, `gmail`, `ingest`, `sources`, `webhooks` (22.9).

**First run.** `fridayd init` and the app's first-run screen ask for timezone, sleep times and daily cap. Run on a Friday that has some of these, `fridayd init` sets only what's missing. Nothing personal is shipped as a default.

### 17.3 Export and import

Settings are set from a file with `friday.toml` (22.9): it is validated whole before anything is written, then each key it sets goes through `settings_set`. There is no export or import command; `export_toml` and `import_toml` in `core/settings.py` write and read every key as TOML (the tests' round trip).

### 17.4 Python rule plugins (personal build)

If `server.allow_plugins` is true, every `*.py` file in `~/.config/friday/rules/` (beside `friday.toml`) is loaded when Friday starts, in the server and in its worker and placer processes; a changed plugin needs a restart. A plugin defines `Rule` subclasses with `@rule_type("name")`, and the rules list then uses them by type.

- A failing plugin is skipped. Its `file:line` error shows in status and the settings screen.
- Rules that reference a missing type are disabled, with a notice.
- The hosted service sets `allow_plugins = false`.

### 17.5 Plain-language preferences

The Preferences screen maps controls to rules. Strength "a little / some / a lot" = weight 3 / 10 / 30. Each control shows the rules it writes, and the expert Rules view shows everything.

| Control | Writes |
| --- | --- |
| Rest days: [days], strength | `time_preference` days, price 1 |
| Prefer [area/preset] on [days] | `time_preference` days_except, scoped |
| Never [area/preset] between [times] | `time_preference` FORBID |
| Good / okay / poor hours (paint on a week grid) | `energy_map` cells 0 / 2 / 6 |
| Keep free: weekday evenings [h], weekends [h] | `reserve` rules; "All of it" is to bedtime by your own hours |
| Finish [area] [n] days early | `finish_early` |
| Work in longer chunks: a little / some / a lot | `chunk_cost` on presets 0.05 / 0.15 / 0.3 |
| Longest deep stretch [h] | `deep_run` threshold |
| [Habit] right after [event kind] | `after_event` |
| Daily load soft limit [h], hard cap [h] | `daily_load`, `daily_cap` |

The Rules view has a **Preview**: change weights or switch rules off, see the change list and before/after totals, then apply.

### 17.6 Dials and paces (`core/pace.py`)

Your settings say how Friday plans a normal day. The **dials** say how hard to push right now. They scale a few settings up or down per day, and nothing else. The engine, the stages and the deadline guarantee don't change: a dial can make the days around a hard deadline lighter or fuller, but it can never make the deadline itself give way.

**The four dials:**

| Dial | Range | Normal | What it scales, per day |
| --- | --- | --- | --- |
| `capacity` | 0.3–1.5 | 1.0 | `daily_load` threshold × c; `deep_run` threshold × c (never below 1 h); allocator utilization × c (at most 0.95) |
| `rest` | 0.5–3 | 1.0 | `reserve` free hours × r; `late_night` weight × r; sleep `debt_factor` × r |
| `spread` | 0–5 | 1.0 | `even_load` weight × s (how evenly hard work is spread across days) |
| `growth` | 0–3 | 1.0 | `open_value` slopes × g; `target_shortfall` weight and target amounts × g |

`pace.scales(dials) -> DayScales` turns dials into these named factors. It is the only place the mapping lives, and it is a short, plain function. The sleep core, the hard daily cap and every forbid rule are not dials: no pace can touch them.

**Paces** are saved dial settings. The shipped ones (editable, like everything):

| Pace | capacity | rest | spread | growth | For |
| --- | --- | --- | --- | --- | --- |
| Normal (default) | 1.0 | 1.0 | 1.0 | 1.0 | Most weeks |
| Easy | 0.6 | 2.0 | 3.0 | 0 | Sick or worn out: light, even days, nothing optional |
| Push | 1.2 | 0.5 | 1.0 | 2.0 | Motivated: side projects and goals fill free time and evenings |

**Pace periods.** At most one is active at a time. A period covers whole planning days, so switching applies to today immediately.
- `pace easy --for 5d` sets Easy for today and the next 4 days. `--until sun` runs through Sunday. With no duration, it lasts until you change it.
- When a period ends, Friday goes back to the default pace. The morning brief says so.
- Switching while a period is active replaces it from today on. Switching to the default pace simply ends the period.
- `pace --capacity 0.7 --for 3d` sets dials directly. It starts from the dials in effect now and changes only the ones you give, so the current setting doesn't have to be a saved pace. The UI and CLI show it as "Custom".
- There are no future-dated periods for now ("away next week" can come later).

**Editing paces:** `pace_save easy --capacity 0.5` creates or changes a pace. Dials you leave out keep that pace's values if it exists, or the values in effect now if it doesn't. `pace_save mine` with no dials saves the dials in effect now. `pace_delete` refuses the default pace and the one in use. The default is the setting `pace.default`.

**Switching cleanly.** The first replan after a `pace` command multiplies `minimize_changes` by `pace.switch_stability` (0.2). The point of switching is to move things, so stability shouldn't hold the old plan in place. The web app always previews a switch (`preview: "full"`) before applying it. The CLI applies at once and prints the change summary and the undo id; add `--preview` to see it first. Like every command, a switch can be undone.

**When a pace can't be honored.** The deadlines stage still comes first. If hard work due soon doesn't fit the lighter days, Friday plans it anyway and reports a pace notice (section 15.3), so you see exactly which days the pace couldn't protect and why.

**Learning.** Every plan records each day's dials, so the dials of any past day can be looked up. Learning (section 21) must condition on them, or a sick week will teach Friday that you're slow.

**Inferred state (off by default).** The dials double as hidden state units: in research, inferring them from comparisons, skipped blocks and check-ins cut regret by 30–40% for users whose moods change, but raised it by 30–60% for users without moods, and a safe gate kept only a quarter of the gain. So Friday never changes your dials or suggests a pace on its own. When `learn.state_inference` is turned on, the inferred state acts only after it passes the per-user gate in 21.3. A pace you pick always wins.

---

## 18. Web app (`web/`)

> **Since M11 the app's look and screens follow the v22 design** (its tokens and patterns are in
> `web/src/theme/nocturne.css` and `friday.css`). Where this section and the app differ, the app wins. It is built for
> the desktop (the Mac app's window), with a narrower layout for small windows; on a phone, Friday is the iPhone app
> (3.6). Its pages are Plan, To-do, Projects, Inbox, Insights, Rules and Settings. The behavior described here
> (commands, previews, undo, drag, live updates, offline reading) still holds.

### 18.1 Stack and structure

- React + TypeScript (`strict`), built with Vite.
- TanStack Query for server state, React Router for the handful of pages, and Tailwind with shadcn/ui (Radix) for primitives.
- API types are generated from the server's OpenAPI schema (`pnpm gen:api`) into `src/api/schema.ts`, with a small typed `command(name, input)` / `query(name, params)` wrapper.

```text
web/src/
  api/            schema.ts (generated), client.ts, events.ts (SSE), offline.ts
  shell/          the frame: sidebar, routes, drawer, event pane, help (Shell.tsx)
  plan/           the Plan page: the calendar grid, blocks and their popovers
  now/            the Dock: what's on now, the timer, naps
  todo/           the To-do page and drawer: quick add, lists, logging work
  projects/ projects-v2/   projects, exams and their prep
  inbox/          the Inbox: suggestions, decisions, questions, the review
  insights/       how weeks went, lengths from what you timed, comparisons
  rules/          the Rules page
  settings/       Settings
  body/           meals and sleep
  breaks/         breaks (days with no times planned)
  pops/ dialogs/ whatif/ search/   pace and shove pops, setup and Ask Claude, trying a change, search (⌘K)
  terms/ updates/                  the terms gate; updates
  components/     shared parts (calendar/useDrag, QuickAdd, ChangeList, …)
  hooks/          useCommand (optimistic + undo toast), useKeys, queries
  lib/            time.ts (grid math), format.ts, and other pure helpers
  theme/          tokens and looks
```

Logic that decides anything about the schedule stays in Python. The client owns layout, interaction and optimistic display only.

### 18.2 Data flow

- **Queries:** `['now']`, `['plan', from, to]`, `['items', filter]`, `['item', id]`, `['review', date]`, `['settings']`.
- **SSE** (`/events`):
    - `items.changed` → invalidate items;
    - `plan.provisional` → store ghosts;
    - `plan.changed` → clear ghosts, then invalidate plan, now and items;
    - `status.changed` → banners.
- **Mutations** go through `useCommand(name)`:
    1. Optimistically update the cache (e.g. move the dragged block).
    2. POST the command.
    3. Draw the quick placement when `plan.provisional` arrives (3.3); a preview's comes in the response.
    4. Show an Undo toast (5 s) that calls `undo` with the returned command id.
    5. On error, roll back and show the message.
- The Now bar's clock ticks on the client. `now` is refetched every 60 s and on `plan.changed`.

### 18.3 Layout

**Desktop (≥ 1000 px):**

```text
┌──────────────────────────────────────────────────────────────────────────┐
│ Now: PS5 · 0:42 left  [Done] [+30m] [Switch ▾]  Next: Lunch  Pace: Easy ▾│
├───────────────┬────────────────────────────────────────────┬─────────────┤
│ Quick add…    │  Mon     Tue     Wed     Thu     Fri  …    │ Drawer      │
│ Today         │                                            │ (on click)  │
│ This week     │            Calendar                         │             │
│ Later         │                                            │             │
│ Someday       │                                            │             │
│ Waiting on    │                                            │             │
└───────────────┴────────────────────────────────────────────┴─────────────┘
```

- The Now bar (56 px) is always visible.
- The To-do pane is 320 px and collapsible.
- The calendar fills the rest.
- The drawer (380 px) opens on click and closes with Esc.
- Banners sit under the Now bar: amber for a lock conflict, red for a failed solve or worker, blue for triage ("2 h of PS5 doesn't fit").

**Tablet (700–1000 px):** the To-do pane collapses to an icon rail.

**Phone (< 700 px):** a bottom tab bar with **Now** (home), **Agenda** (list by day, not a grid), **To-do** and **More**. There is a floating quick-add button, the drawer becomes a full-screen sheet, and long-press drags on the agenda's day grid.

### 18.4 Calendar component

- **Views:** day, 3-day and week. The vertical axis runs from the earliest wake to the latest bedtime in settings, in 15-minute rows.
- **Day header:** date, planned / cap hours ("6.5 / 10 h"), the day's points, and the pace name on days that don't use the default ("Easy").
- **Due lane:** a thin lane under the headers shows due markers.

| Element | Looks like |
| --- | --- |
| Block | Area color fill; title; area in small text; `~` before an estimated length |
| Preferred pin | Dashed border |
| Locked pin | Solid border and a lock icon |
| Tentative | Faint dashed outline, "could fit here" |
| Ghost (provisional) | Translucent outline with a soft pulse until the solver confirms |
| Fixed item | Neutral gray, no fill color; repeating ones marked ↻; shoves striped |
| Sleep | Core in diagonal stripes; margin lightly shaded |
| Reserve window | Faint tint behind the column |
| Now line | Red line across today |
| Moved since you last looked | One pulse, plus a small "from Tue 3pm" label for 10 s |

**Interactions:**
- **Drag a block** to pin it there as preferred; hold Shift to lock it. Moves snap to 15 minutes.
- **Resize the bottom edge** to pin with a new length.
- **Drag a block onto the To-do pane** to unpin it ("let Friday decide").
- **Drag a To-do row onto the calendar** to pin that item there.
- **Select empty time** for a menu: Shove, Add fixed item here, Show what fits.
- **Click** opens the drawer.
- **Keyboard:** arrows move the selected block by 15 minutes, and Enter opens it.

Drag is built on pointer events in `useDrag`, with no library. Block geometry (`top`, `height`, overlap columns) is computed in `lib/time.ts` and unit-tested.

### 18.5 To-do pane

**Quick-add** is at the top. As you type it calls `q/parse` (debounced 120 ms) and shows the recognized tokens as chips under the input; Enter runs `add`.

**Sections:**
- Today
- This week
- Later
- Someday: no due date and nothing planned in the horizon.
- Ongoing: open items, each showing hours planned this week and hours done.
- Waiting on: blocked by a dependency.
- Suggested: from M10.

**Each row** shows:
- a checkbox (done);
- the title and area dot;
- a scheduled chip ("Tue 2pm", or "not planned");
- a slack badge when slack < `soon_hours` ("start by 4 pm");
- the length (`~2h` when estimated);
- a "finished?" prompt when remaining is 0.

Filter chips by area, search, and a drag handle complete the pane.

### 18.6 Now bar

**Content:**
- The current item with elapsed and remaining time.
- **Done**, **+15 / +30 / +1h** (raises the item's remaining amount), **Switch ▾** (safe swaps), and **Stuck**, which logs friction to the command log and opens the safe swaps.
- Next up.
- An alerts badge.
- **Pace chip** at the right end: "Pace: Easy · to Fri" (just "Normal" by default). It opens the pace sheet (18.9).

**Free time:** the bar says "Free until 2pm · 3 things fit ▾".

**A running timer** shows Stop instead of Start.

### 18.7 Drawer

- **Fields:** title, area, preset and due editable inline. "More" shows every facet.
- **Progress slider.**
- **Dependencies:** add with `after:` search.
- **This item's blocks.**
- **Why:** the plain sentence plus per-rule cost bars.
- **Try elsewhere:** pick a time or "cheapest other place". It answers instantly with the per-rule difference, or the wall that forbids it (16), then **Move there**. "What else would move" loads after a ~1 s warm run.
- **Pins.**
- **History:** this item's command log, with actors.
- **Actions:** Start, Done, Drop, Pin/Unpin, Make tentative.

### 18.8 Palette (⌘K)

Typing free text offers "Add: …" first, with chips. Otherwise it fuzzy-searches commands (Shove 1h, Replan, Review today, Go to week) and items (opens the drawer). Every command in the palette is a registry command.

### 18.9 Other screens and dialogs

| Screen | Contents |
| --- | --- |
| **Review** (in the Inbox) | The day's gaps, by task (section 8): each answered all done, some minutes, none, or finished (`review_task`). Pending questions (21.4–21.6) wait in the Inbox too, at most 3 a day: a comparison shows two versions of an upcoming day side by side ("Which looks better?" A / B / Skip); a rule proposal or wall question is one sentence with Yes / No |
| **Weekly review** | Planned vs actual by area; hard deadlines hit; where time went; manual moves; what Friday learned this week, with evidence and Approve / Reject for suggested weight changes (21.2) |
| **Settings** | Preferences (17.5), Rules (expert, with Preview and Copy as TOML), Presets, Paces (edit dials, rename, set default), Learning (modes per module, the multipliers with their evidence, state inference on/off, reset), Areas, Sleep and caps, Plugins status |
| **Pace sheet** | Saved paces as a list; the four dials as sliders (moving one makes it Custom); how long: Today, 3 days, Rest of week, 1 week, Until I change it; a preview of the change ("6 h of side projects paused · 4 items moved · heaviest day 4.5 h (Fri) · all deadlines met"); Apply, and Save as… |
| **Shove pop** | 30 min, 1 h, 2 h, Rest of today, Whole day…, Custom; the result ("Cleared …"), or the must-do list with Shove anyway / Keep must-dos / Cancel |
| **Triage** (a decision in the Inbox) | Ranked options with late hours saved; Apply runs the command(s); or leave it late (`late_accept`) |
| **Lock conflict** (a decision in the Inbox) | Each lock that makes work late and what it makes late; let it move (`resolve`) or keep it (`lock_keep`) |

### 18.10 Keyboard shortcuts

Single keys work only when nothing that takes text, and no dialog, has focus (`web/src/hooks/useKeys.ts`). Each is
changed in Settings → Shortcuts (setting `shortcuts`, 21 Dec) but `⌘F`, the arrows and `Enter`; these are Friday's own
(`web/src/lib/shortcuts.ts`). Three work from any app, registered by the Mac app unless your Mac uses them
(`Mac/Sources/Shortcuts.swift`): `⌃⌥⌘F` Friday, `⌃⌥⌘N` a new event, `⌃⌥⌘A` Ask Claude.

| Key | Action |
| --- | --- |
| `n` | Quick add (the to-do drawer on the Plan page, else the To-do page) |
| `⌘K`, `⌘F` | Search |
| `d`, `3`, `w`, `m` | Day, 3-day, week, month view |
| `[` and `]` | Previous and next |
| `t` | Show or hide the to-do drawer |
| `s` | Shove |
| `p` | Pace |
| `space` | Start or stop the timer on the current item |
| `↑` and `↓`, `Enter` | Move the selected block 15 minutes earlier or later; open it |
| `⌘Z` | Undo the last command |
| `⌥⌘1`–`⌥⌘9` | Show or hide a hidden calendar, in the order of the Show menu |
| `⌃⌘1`–`⌃⌘6` | Plan, To-do, Projects, Inbox, Insights, Rules: the Mac app's Go menu |

The month is one long scroll of weeks (`plan/monthScroll.ts`): they run on past a month's end under the weekday names, the title and the small month follow the month reached, and the days of the others are dimmed. `[`, `]`, the arrows and Today glide there. Only the months near the one shown are filled in, and those are read ahead.

### 18.11 Themes, offline, errors

- Light and dark themes follow the system setting. Colors are CSS variables.
- In M8 the PWA caches the app shell and the last plan, so it opens read-only when the server is unreachable, with a banner.
- Every failed command shows its server message; there are no silent errors.

---


### 18.12 Logging and reading a stretch back (M16)

`fridayd` writes `data_dir/logs/fridayd.log` (rotated at 5 MB, five kept; `server.log_level`): every command with its actor, input, time and outcome (queries at debug), every plan with its reason, generation, seconds, block count, late hours and notices, syncs that brought something in, and every error with its traceback. The app reports what breaks on screen (`window.onerror`, unhandled promise rejections) through the `report` command, which lands in the log and keeps the last 50 in `kv` for `diagnose`. The `diagnose` query lists the last `hours` in order: commands (and what undid them), each plan with how today's work was cut into pieces ("Prep: CHEM Prelim 2 in 6 pieces today, 3 touching"), jobs that failed, and reports; the CLI prints it as a table. The `plan` query shows touching blocks of one item as one block: replans cut the plan at the moment they run and the pieces stay in the record.

## 19. CLI

The CLI is generated from the registry (through `api/verbs.py`): `friday <verb> …`, a verb's underscores as hyphens (`settings-set`, `pace-save`), with arguments from the pydantic input. `add` takes a quick-add line as its argument. Its only setting is `server` in `~/.config/friday/cli.toml` (default `http://localhost:8765`), overridden by `FRIDAY_SERVER`. Every command takes `--json` (print the raw response). Exit codes: 0 success, 1 bad input, 2 server unreachable, 3 server failure. Ids are accepted with or without their letter. Output is plain aligned text built by `render.py` with `rich`; color only for area dots and warnings, so it reads in any terminal. Times are on your clock (`clock`, 12-hour by default) and dates in US order.

**Ids:**
- items print as `T42`;
- plans as `P7`;
- commands as `C881` (for `friday undo C881`);
- blocks as `T42@Tue14:00` (an id typed back as it is, so on the 24-hour clock always).

```text
$ friday add "PS5 #cs1110 due tue 5pm ~3h"
Added T58  PS5 · CS 1110   3 h   due Tue, Oct 20, 5pm   (C881, undo: friday undo C881)
Probably Mon 7pm-10pm (planning…)

$ friday now
Now   PS5 · CS 1110   2pm-4pm       0:42 left
Next  Lunch           4pm-4:30pm
Safe to switch to:  Reading ch 4 (psych) · Laundry · Blog draft
! Start by Tue 6pm:  Lab report (soon)

$ friday shove 2h
Cleared today 2:10–4:10pm   (C890, undo: friday undo C890)

$ friday pace easy --for 5d
Easy pace, today through Fri, Oct 23. Then back to Normal.   (C902, undo: friday undo C902)
Side projects paused (6 h). 4 items moved. Heaviest day Fri 4.5 h. All deadlines met.

$ friday pace --growth 0.5 --for 2d
Custom pace (Normal, growth 0.5), today through Sat.

$ friday pace-save easy --capacity 0.5 --rest 2.5
Saved pace Easy: capacity 0.5 · rest 2.5 · spread 3 · growth 0

$ friday paces
Default  Normal   1.0  1.0  1.0  1.0
         Easy     0.5  2.5  3.0  0.0
         Push     1.2  0.5  1.0  2.0
Now: Custom (growth 0.5) through Sat

$ friday why T58@Mon19:00
T58@Mon19:00
Due Tue 5pm; 21 h of slack. Avoids your poor-energy morning. Costs 1.0 for late night.
  late_night     1.0
  energy         0.0
  total          1.0
```

---

## 20. No notifications: the Inbox, the brief and webhooks

Friday sends no notifications. They were removed on 27 Oct: Web Push, ntfy, the `notify` job, the notification types and their action buttons are gone, and the `notifications` and `push_subscriptions` tables are unused (`NotifySettings` in `core/settings.py` keeps only `app_url` and `morning_brief`). What only you can decide waits in the Inbox, with a count beside it in the sidebar and on the Mac app's Dock icon (`Mac/Sources/DecisionsBadge.swift`):

- **Decisions** (`commands/decisions.py`): a lock that makes work late (keep it, `lock_keep`, or let it move, `resolve`; 15.3), and work that will be late (triage's options, or leave it late, `late_accept`; section 16). Until you answer, the plan goes on; nothing waits on you.
- **The review** (section 8): only the gaps, by task.
- **Questions** (21.4–21.6) and suggestions from the outside world (22.1).

What remains:

- **`settle`** answers one of the plan's past blocks before the review (done, partly, not done), as a block's card offers; the review keeps that answer.
- **The brief** (20.4): with `notify.morning_brief` on, Friday's first look each morning opens with it.
- **Webhooks** (22.8), for other tools.

### 20.4 The brief

`q/brief` returns:
- today's big rocks: up to 5 items ranked by (hard deadline within 48 h, slack, planned minutes today);
- today's fixed items;
- alerts;
- the pace, when it isn't the default or has just ended ("Easy pace until Fri", "Back to Normal today");
- a one-line summary.

It returns both JSON and plain text, so the app's morning look, a voice assistant or another tool can include it. On a break day the rocks are the day's list and there's no pace.

---

## 21. Learning and the supervisor (`learn/`)

Friday learns how you like your time arranged from what you tell it and what you do, without letting one odd day move it much. A small logical layer, the **supervisor**, decides where each kind of feedback goes. Everything learned lives in a versioned **learned profile**, separate from your settings: every plan records the profile version it used, so determinism holds, and the profile can be inspected, approved and reset.

The methods and defaults here come from research on simulated users (24.4). Those numbers rank the methods; their absolute values won't transfer exactly to real use.

### 21.1 Where feedback goes

| Feedback | Goes to | How |
| --- | --- | --- |
| A plan that breaks a hard rule (a bug), or a new "never" rule from you | A wall | A forbid rule or a lock; the kernel can never produce it again |
| A comparison you answer ("which Thursday looks better?") | Learned weights | The preference model (21.2) |
| A drag: your version beat Friday's | Learned weights | The same model, counted 3× (drags come from behavior, so they are the cleanest evidence) |
| Moves in the replan right after a pace switch | Nothing | They reflect the switch, not your taste |
| Comparisons that contradict each other over time | Noise, or state if inference is on | The per-user test in 21.3 decides |
| Skipped blocks, "not done", check-ins | State evidence | Used only when state inference is on (21.3) |
| Comparisons no weights can explain | A rule proposal | 21.5 |
| Work logged inside a "never" window | A wall question | 21.6 |
| The weeks you actually live | Durations and the energy map | 21.7; not used for weights (in research, likelihood learning from lived weeks barely learned) |

### 21.2 Learned weights (`learn/preferences.py`)

- **Features.** φ_r(plan) = rule r's total cost at its hand-set weight. These are exactly the per-rule totals the evaluator already computes. Learned multipliers θ_r scale each soft rule's weight (12.2). `late_work` and `quota` are never learned.
- **Model.** Bradley–Terry: the probability that you prefer A to B is

```latex
P(A \succ B) = \sigma\!\left(-\,\frac{\theta \cdot (\varphi_A - \varphi_B)}{\lVert \varphi_A - \varphi_B \rVert_1 \; s}\right), \qquad s = 0.05
```

  Normalizing by the size of the difference keeps big and small comparisons on one scale.
- **Prior and fit.** θ_r ~ N(1, 1), θ_r ≥ 0.02. MAP fit with scipy's L-BFGS-B over every comparison and drag so far (drags weighted × `drag_weight`, 3). Refit once a day's review is complete and added evidence. It takes milliseconds.
- **Applying it** (`learn.weights`):
    - `off`;
    - `suggest` (default): the weekly digest proposes changes with their evidence, e.g. *"Raise late_night × 1.4: you preferred the earlier plan in 5 of 6 comparisons"*, and applies them when you approve;
    - `auto`: apply within bounds, at most × 1.5 or ÷ 1.5 per rule per week.
- **Answer noise.** A per-user temperature is fitted by cross-validation over 0.02–0.5. Consistent users sit near 0.05–0.08, noisy ones at 0.18–0.5. It sets policy (how many questions to ask, whether contradictions are noise), never the fit itself (using it in the fit hurt users whose moods change).
- **Research result.** Bradley–Terry beat every alternative tested on held-out accuracy (0.85–0.87 vs 0.77–0.79 with no learning), and was the most robust to deliberately inconsistent answers. The alternatives were a ranking QP with hard constraints, contrastive divergence from lived weeks, and max-margin from drags only. The QP learned fastest from consistent users but bent to noise.

### 21.3 State: dials as hidden units (`learn/state.py`, off by default)

When `learn.state_inference` is on:

- **The model.** Four state units h, one per dial. They act multiplicatively on the learned multipliers: θ_eff = θ × exp(U h). U is seeded from what each dial means: capacity lowers the `daily_load` and `deep_run` weights; rest raises `late_night` and the `reserve` rules; spread raises `even_load`; growth raises `open_value`, `target_shortfall` and `unscheduled`. The multiplicative form is deliberate: an additive one let taste and state trade off, so normal weeks read as "motivated". Each week's h is inferred (MAP) from that week's comparisons, skipped blocks and optional one-tap check-ins (tired / normal / motivated), given your taste θ. How strongly skips and check-ins indicate each state is fitted jointly over all weeks.
- **The gate.** Inferred state is used only after it has earned it, per user: it must predict next week's comparisons at least `state_gate_nats` (2) better, cumulatively, than taste alone at taste's best answer temperature. That baseline matters. Compared with an uncalibrated baseline, state units "win" just by softening predictions, which fits noisy answers without any real state.
- **When it acts.** In weeks where you haven't picked a pace, the planner uses θ_eff in place of θ. A picked pace always wins: its dials apply through `DayScales` as usual, h is set to 0 for those days, and the pace is recorded as that week's known state.
- **Never automatic otherwise.** Friday never changes dials or suggests a pace while inference is off.
- **Research result.** Always-on units cut regret 30–40% for users with real mood swings and raised it 30–60% for everyone else. The gate made them harmless for users without moods but recovered only a quarter of the gain, because with a few comparisons a week the units need many weeks to prove themselves. Single-week readings were wrong 23–42% of the time for users without moods. Hence off by default, and per-user rather than per-week decisions.

### 21.4 Which comparisons to ask (`learn/queries.py`)

- **Candidates** are pairs of plans for the coming days, drawn from fixed-temperature samples (11.13), so both options are realistic.
- **Choice:** query-by-committee. Fit 6 bootstrap copies of the preference model and ask the pair they disagree on most.
- **Budget:** at most `questions_per_day` (3) and `questions_per_week` (15), one tap each. (The first draft had 2 a week; at that rate proposals, which need about 40 answers, took months.) Questions wait in the Inbox (and Insights shows the comparisons), never as notifications.
- **Stop asking** when the committee's disagreement on its own top pair drops below 20%, or when your fitted answer noise is high (above 0.15).
- **Research result.** For consistent users, query-by-committee reached 90% held-out accuracy in 10–12 questions vs 25 for random pairs. For noisy users every strategy first made accuracy worse than the hand-set weights, which is why asking stops.

### 21.5 Missing rules (`learn/proposals.py`)

- **Detection.** From week `proposal_from_week` (6) and once at least `proposal_min_comparisons` (40) answers and drags are in, every `proposal_every_weeks` (2), Friday tests a grammar of candidate rules: `time_preference` templates (11 day sets × 6 time windows × scope any or deep work = 132). For each it measures the 5-fold cross-validated gain in comparison log-likelihood from adding that feature.
- **Proposal.** The best candidate above `proposal_min_gain` (0.114 nats per comparison) is proposed in plain words: *"You seem to prefer no work on Friday and Saturday evenings. Add that as a rule?"*
    - **Yes** adds the rule (its weight is then learned like any other).
    - **No** removes that template from future proposals.
    - Nothing is ever added without your yes.
- **Research result.** The right rule was found for 6 of 6 test users by week 4 and was the top candidate at every later check. Users with nothing missing got false proposals in 33% of week-4 checks, 17% at weeks 6–8 and none from week 10, hence starting at week 6 and always asking. Only time-of-day/day-of-week templates were tested; other template families need their own tests before shipping.

### 21.6 Walls never soften silently

When timer, review or retro progress lands inside a `FORBID` window, Friday asks once, at the first such event: *"You worked during 'no errands after 9pm'. Keep it as a hard rule, or make it a strong preference?"* With questions off, it proposes the softening after 3 such events in 3 different weeks within 6 weeks. It is still a proposal. In research, asking once had by far the lowest regret: softening after one event dropped every one-off user's wall, and never softening was worst.

### 21.7 Durations and the energy map (M9b)

Both learn from what you actually did, never from comparisons, and only from days at the default pace (a sick week
mustn't teach Friday that you're slow). Both are new modules of the learned profile with their own mode
(`learn.durations`, `learn.energy`: off / suggest / auto, default suggest) and their own reset.

**Durations.** Friday's lengths read what you timed directly (§6.6), from the first thing timed, on until you switch it
off (`learn.durations` off, or the switch in Insights; the two are one switch). Off, every new length is its size's or its kind's usual one,
and Insights judges none.
Until 22 Dec a model was fitted here nightly (log minutes by area, preset and title cluster, empirical Bayes; the 80th
percentile for hard deadlines) and offered once it scored better on held-out work. In real use its guesses ran about twice
too long: its clusters matched titles by their letters, and it showed the cautious end as the guess.

**Energy map** (`learn/energy.py`; settings `energy_map` stays yours, the learned part is added to it).

- **Cells**: 7 days × 48 half hours, as `energy_map`.
- **Evidence per cell**: for each planned block of deep or light work that covered the cell, whether it *happened
  as planned* (a timer session started within 15 minutes of the block's start, or the review answered done) and,
  when timed, the speed ratio actual ÷ planned.
- **Estimates.** Happened: the cell's s of n, smoothed with the neighboring half hours of the same day
  (weight 0.5) and the same half hour on neighboring days (weight 0.25), shrunk toward your overall rate r (a
  prior worth 4 blocks). Speed: the mean log ratio less your usual one, shrunk to 0 by n / (n + 5).
- **Price.** A cell's learned price for deep work, in points an hour, is 4 × (r − P(happened) − 1.5 standard
  errors, at least 0) plus 2 × the
  shrunk log speed ratio, clipped to [0, 6] (§17.5's poor-hour price is 6), added to your map's price. It is
  relative to your own rate, so work that slips everywhere alike makes no hour look worse (M9b: against a fixed
  0.8, a simulated student who skipped 8% at random got 98 priced cells).
- **Bounded exploration.** A cell with fewer than 4 observations gets no learned price, so early misses don't make
  a cell look bad forever; and once a week the planner may place one deep block in an unobserved cell that your
  own map doesn't price (only when that costs less than 1 point).

### 21.8 The learned profile

- **Contents:** θ, answer noise, the state model and gate status, accepted and refused proposals, and wall decisions.
- **Versioning:** each change creates a new version with its evidence. Plans record the version they used.
- **Control:** modes per module (off / suggest / auto), a weekly digest of what changed and why, and reset per module or all.

---

## 22. Outside world (M10)

Friday reads the outside world into a review inbox, publishes its plan one way to Google Calendar, and opens
itself to assistants through MCP. Principle 7 holds: an LLM only proposes (section 0). Principle 12 holds:
nothing outside changes the schedule until you accept it, except calendars and feeds you mark **trusted** (22.2)
and connected apps you let bring to-dos straight in, which you have reviewed once by choosing them.

Beyond the milestones below, Friday also reads the Mac's calendars and Reminders (sent by the Mac app, 3.6), mail
beyond Gmail by app password over IMAP (`commands/mail_app.py`), and connected apps (`integrations/`: Todoist, Notion,
Asana, Trello, Jira, Linear, GitHub, Google Tasks, Microsoft, TickTick, Canvas, Slack, …). A connected app's to-dos
come in through the Inbox's own pieces (its first read as one batch, by default); the app owns their title, due,
notes and whether they're done, Friday their length, kind and place in the plan; done and reopen go back through
`source_writes`. Changes you make in Friday to an event from a calendar you may edit are written back to it
(`commands/eventwrites.py`, `event_writes`). A calendar gone from its account (deleted, or signed out) is stopped
automatically after the next read, and said so (`commands/fetching.py` `gone_calendars`).

**Milestones:** M10a the inbox, ICS feeds, uploads and LLM extraction, and the quick-add fallback; M10b Google
Calendar (read and publish); M10c Gmail; M10d MCP and webhooks. Each ends with its own gate.

### 22.1 Sources, raw inputs and the inbox (`ingest/`)

| Table | Columns | Notes |
| --- | --- | --- |
| `sources` | id, kind (`ics`, `gcal`, `gmail`, `upload`, `mac`, a connected app's, …: any name of 2–40 characters, checked against `integrations/`), name, config (JSON), trusted, enabled, last_sync_utc, last_error, failures | One row per feed, calendar, mailbox, upload or connected app |
| `raw_inputs` | id, source_id, external_id, received_utc, content_hash, content (text; files under `data_dir/inputs/`), status (`new`, `extracted`, `ignored`, `failed`) | Everything is stored before anything is read from it, but a link's descriptions; UNIQUE (source_id, external_id). Later `counted` (JSON, `commands/sizes.py`): the size its instructions say, with where Canvas keeps them and when to ask again |
| `suggestions` | id, raw_input_id, batch_id, command, input (JSON), quotes (JSON: field → verbatim text), confidence, duplicate_of, status (`pending`, `accepted`, `rejected`, `superseded`), decided_utc | One proposed registry command each |

- **Flow:** fetch → store raw → extract (fixed rules for ICS and calendars; the LLM for mail and documents) →
  validate each proposed input against the command's own input model → duplicate check → suggestion.
- **Only what can still be done, as it can be accepted:** an `add` already due (or over) when it is read is
  dropped; a set-time kind with no time (a meeting still to arrange) is proposed as an Errand, and deadline work
  with no due date as soft, so accepting never fails on a missing time.
- **Duplicates:** same identity text (6.6) and a due or start within 24 h of an open item's: the suggestion is
  marked `duplicate_of` and shown folded; accepting it edits the existing item instead of adding one. A set-time
  event at the very minute of one you have, one title's words inside the other's ("MATH Prelim 2", "Prelim 2"),
  is that event too (M16).
- **Updates:** a changed external item (same `external_id`, new content) makes a suggestion that edits the item it
  made, shown as a diff; the older pending suggestion is `superseded`. When one input made several items (an exam
  and its prep), each proposal edits the one of its kind: an exam's prep never edits the exam (M16).
- **Commands:** `source_add`, `source_edit`, `source_remove` (`forget: true` also deletes its raw inputs and
  files), `sync_now`, `suggestion_accept` (with optional edits to the input), `suggestion_reject`, `batch_accept`;
  query `inbox`. Accepting runs the suggested command as you, so it is undoable like anything else.
- **The app:** the To-do pane's **Suggested** section (count, top three), and an Inbox screen: each suggestion as
  the item it would make, its source, and every field's quote highlighted; Accept, Edit, Reject; batches
  (a syllabus) reviewed as one with Accept all.
- **Instructions** (24 Dec): Canvas's planner doesn't send them, so after its ordinary read is in the plan
  `integrations/instructions.py` asks for those of open assignments that are new or changed (`updated_at`), up to 100
  of a course per request; a course that refuses is asked again a day later, one out of reach an hour later. A link's
  come with its events. They're counted and let go of: never stored, logged, answered or sent
  (`tests/integrations/test_instructions_stay_here.py`).
- **Jobs:** `sync` every `ingest.poll_min` (30) per enabled source; extraction runs in the job loop, never in a
  request.

### 22.2 Calendar feeds (ICS) and Google Calendar reading

- **ICS** (`ingest/ics.py`, `icalendar`): a URL polled with `httpx`. `VEVENT`s become fixed items (event kind
  `class` when the summary or a source rule says so, else `other`); an `RRULE` becomes a series. A `VEVENT` of no
  length, or whose summary matches the source's due pattern (default: `^(due|deadline)[: ]` or Canvas's
  assignment feed), becomes an assignment due at its start. `VTODO`s with `DUE` become assignments.
- **Google Calendar read** (`sync/gcal.py`): the calendars you pick are read, from yesterday to `allocator_weeks`
  ahead (a paper due in five weeks on Canvas is paced from now, M15), every `poll_min` with sync tokens into
  fixed items marked with their calendar; events you decline are left out; all-day events come in as
  `blocks_time = 0`, in the all-day strip (`gcal.include_all_day`, on by default since 15 Nov, for Mac calendars
  and calendar links too). A repeating event's rule (yearly, monthly, weekly on some days) is read from the event
  its instances come from, and kept with them for Repeating; when it can't be read, the weekdays of its instances
  stand in.
- **Trusted sources** (a per-source switch, off by default): their fixed events go straight in as fixed items
  (as `actor = "sync:<source>"`, logged and undoable); anything that isn't a fixed event still goes to the inbox.

### 22.3 Publishing to Google Calendar (`commands/google.py`)

- One calendar named "Friday" (created on first publish), written only by Friday. Each block of the current plan
  inside the horizon is one event (title, area color, a link back to the app, the block key in
  `extendedProperties.private.friday`); tentative blocks are marked "maybe".
- After each new plan, debounced to once every `gcal.publish_debounce_s` (60): events are created, moved or
  deleted to match, by block key. Changes made to that calendar in Google are overwritten (it is a view).
  Fixed items that came from Google aren't copied back.

### 22.4 Gmail (`sync/gmail.py`)

- **What is read:** only messages matching your query (setting `gmail.query`, default
  `newer_than:14d -category:promotions -category:social -category:forums`), newest first, at most
  `gmail.max_per_sync` (50), through the history API after the first sync. Headers, the plain-text body (HTML
  stripped) and attachment names are stored; attachments are fetched only when they are PDFs under 5 MB and the
  message passes the pre-filter.
- **Pre-filter** (no LLM): a message goes to extraction only if it matches a sender rule (default: any address at
  a domain you list, e.g. your university's) or a keyword rule (due, deadline, exam, quiz, assignment, submit,
  meeting, invite, reschedule, cancelled, prelim, midterm, homework, problem set, lab report, rsvp, form,
  application; plurals too), or is from a person (not bulk) asking for something by a day ("by Friday", "by
  Nov 1", "by 11/15"), so most mail never leaves the machine. Words and senders are edited in Integrations.
- **Threads:** only the newest message of a thread is read (it quotes the others); earlier ones are logged as
  skipped for that reason. When a thread already gave suggestions, the AI is told their titles and proposes only
  what is new, so a reply and its answer don't make the same task twice in other words.
- Gmail "done" signals (a submission receipt marking an item done) stay deferred.

### 22.5 LLM extraction (`ingest/extract.py`, `ingest/llm.py`)

- **One call per raw input** (an email, a document, a syllabus), with one forced tool, `propose_items`, whose
  schema is a list of `add` inputs (title, preset, area, due, start/end, length, repeat) each with `quotes`
  (field → the exact source text it came from) and a confidence. The prompt gives today's date, your timezone,
  your areas and presets, the input, and your **notes** (setting `notes`, Settings → About you: up to 40 lines
  in your own words, such as "PHYS labs are done in the lab session"); no other personal data. Notes are told
  once instead of learned: the model leaves out what they say needs no time and uses the lengths they give. The
  calendar sorter (M13) reads them too and may answer, per entry, `skip` (no suggestion) or `minutes` (the
  length of work due). Rejecting a suggestion offers "why not?", which adds a note (M16).
- **Checks:** every quote must occur verbatim in the input (else that field is dropped); dates must resolve in your
  timezone; each item must pass the `add` input model; low confidence (< 0.5) is shown but unticked.
- **Model and cost:** `llm.model` (default `claude-sonnet-5-5`; `claude-haiku-5-5` is cheaper for mail),
  `llm.daily_calls` (default 50) and `llm.daily_tokens` (default 500k); past the budget, inputs wait for
  tomorrow and a banner says so. Results are cached by content hash, so a message is never sent twice.
- **The AI** (`llm.provider`, Settings → Integrations → AI; `ingest/llm.py`): none until you
  choose one (24 Dec: `none` is the default, and with it `llm.client` gives no client at all, whatever commands and keys
  are there; migration 059 keeps Claude for a Friday set up before that). Claude is asked through the `claude` command
  signed in as you when it's installed (no key needed), else the Anthropic API; also OpenAI, Gemini,
  Grok, Meta's Muse, any service that speaks OpenAI's chat API at an address of its own, or a model on this Mac. Mail
  never goes to Google's `agy` command, which has what it's asked on its command line: the key behind it reads it, or it
  waits and its mailbox says why.
- **The key**, when one is needed: from its section of `secrets.toml` beside `friday.toml` (mode 0600), else its
  environment variable (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `FRIDAY_AI_KEY`); never in settings, exports or logs.

### 22.6 Uploads and syllabi

- Upload a PDF, image or text in the app (Inbox → Add document), or send it to the `document_add` command (a name, a
  media type and the content: text, or base64 for a PDF or image). It becomes a raw input
  of an `upload` source. PDFs and images go to the model as documents; an AI that takes only text gets a
  PDF's own words, which quotes are checked against too (`llm.pdf_text`: `pdftotext` where it's installed, else
  Friday's own reader, `ingest/pdf_reader.py`).
- A syllabus is recognized by the model (one tool field) and produces **one batch**: an area, the class series,
  dated assignments, and exam-prep items `before:` each exam, reviewed together.

### 22.7 Natural-language quick-add fallback

When the grammar leaves a line with no recognized time or length and you press **Ask** (or Enter twice), one
call (`ask_ai`) returns the fields it would add. They are shown as chips exactly like a parsed line, and nothing
runs until you press Enter. It counts against the daily budget.

**Ask Claude** (`ask_claude`, `commands/claude.py`) goes further: you say what you want in your own words ("move my
5pm to Thursday", "prioritize assignments over readings"), or the Rules page sends a rule its grammar can't read, and
Claude proposes Friday's own commands, each with a sentence. Each proposal is checked against its command's input
before you see it, and nothing runs until you apply it, one or all, so each can be undone.

### 22.8 MCP server and webhooks (`server/mcp.py`, `mcp`)

- **Tools are generated from the registry**, like the HTTP API and the CLI: every query a read tool, every
  command a write tool with a `preview` argument; descriptions from the commands' docstrings and input models.
- **Transports:** stdio (`fridayd mcp`, for a local assistant) and streamable HTTP at `/mcp` on the same server.
- **Tokens:** `token_add(name, scope)` (scope `read` or `read-write`) returns a token once; requests carry it as a
  bearer token; the actor recorded for its commands is `mcp:<name>`. `token_remove` revokes it. Settings lists
  them with last use.
- **Webhooks** (`notify/webhooks.py`): `webhooks` settings, a list of {url, events}: Friday POSTs `plan.changed`
  and `item.done` as JSON, signed with HMAC-SHA256 (`X-Friday-Signature`) when `[webhooks] secret` is set in
  `secrets.toml`, tried 3 times. `block.started` and `slack.low` may be listed, but nothing sends them since
  notifications were removed (section 20).

### 22.9 The config file

Everything in this section, and any other settings key, can be set in **`friday.toml`** (`~/.config/friday/`, or
the path in `FRIDAY_CONFIG`). Each table is a settings key (`SETTINGS_TYPES`, §17.2), as `export_toml` writes them,
plus the M10 tables below.

```toml
[llm]
provider = "claude"                # none (the default), claude, openai, gemini, grok, muse, compatible or local
model = "claude-sonnet-5-5"        # or claude-haiku-5-5 for mail
daily_calls = 50
daily_tokens = 500_000

[google]
client_file = "~/.config/friday/google_client.json"   # the OAuth client you made in Google Cloud

[gcal]
read = ["primary", "Classes"]      # calendars to read
trusted = ["Classes"]              # their events skip the inbox
include_all_day = false
publish = true                     # the "Friday" calendar
publish_debounce_s = 60

[gmail]
query = "newer_than:14d -category:promotions -category:social -category:forums"
max_per_sync = 50
sender_domains = ["cornell.edu"]
keywords = ["due", "deadline", "exam", "quiz", "assignment", "submit", "meeting", "invite", "reschedule", "cancelled"]

[ingest]
poll_min = 30

[[sources]]                        # ICS feeds
name = "Canvas"
url = "https://canvas.example.edu/feeds/calendars/user_xxx.ics"
trusted = false
due_pattern = "^(due|deadline)[: ]"
```

- **How it applies.** At start, and within a minute of the file changing, fridayd validates the whole file
  (nothing applies if anything is wrong; the error shows as a red banner and in Settings) and writes each key it
  sets through `settings_set` as actor `config`, so every change is logged and undoable like any other. It is read
  before Friday is set up too, and taken as read only once all of it is saved: a busy database is tried again the
  next minute.
- **A table changes what it names.** The rest of that setting stays as it is (24 Dec, the second audit: a `[time]`
  table with only `day_start` took the timezone away), also inside a part with fields of its own (`[sleep.mon]`,
  `[paces.Easy]`, `[breaks.pause]`); a list, and a mapping of your own names inside a part (`[pace.weekly]`), is
  given whole. So a line taken out of the file leaves its value as it was, as deleting the file does. A `[time]`
  table that names no timezone leaves the timezone yours: `fridayd init` and this Mac's moves still set it.
- **The file wins for what it sets.** Keys the file sets show in the app as "set in friday.toml", read-only, so
  the app and the file never fight; keys it leaves out stay editable in the app. Sources listed in the file are
  matched by name and created, updated or disabled to match.
- **Secrets stay out of it:** `ANTHROPIC_API_KEY` from the environment or `secrets.toml` beside it (mode 0600),
  Google tokens in `data_dir/secrets.json`. The file only points at the OAuth client JSON.

### 22.10 Secrets, privacy and failure

- Google OAuth uses your own Google Cloud OAuth client if you keep one (Desktop type, its JSON named in
  `friday.toml`, else `google_client.json` beside it), else a client bundled with the app when the build carries one (never in git, and
  not in downloaded releases, C77; `sync/google_auth.py` `client_to_use`); the loopback redirect flow (Connect in Settings → Integrations, or
  `fridayd google-login`, opens the browser once); and the narrowest scopes: `calendar.readonly` and
  `calendar.app.created` (only the Friday calendar) for M10b, `calendar.events` to write your changes to events
  back, `gmail.readonly` for M10c, and `tasks` once you connect Google Tasks.
  Tokens live in `data_dir/secrets.json`, one per Google account under its address (found from its primary
  calendar, so no extra scope); the single token older versions kept still counts until the sync names it.
- `source_remove(forget: true)` deletes a source's raw inputs and files; extraction results are kept only as the
  suggestions you accepted.
- A source that fails shows its error in Settings and as a red banner after 3 failures in a row; other sources go
  on. Nothing external is ever needed to plan.
- New dependencies, as listed in §4.2: `icalendar`, `anthropic`, `google-auth-oauthlib`,
  `google-api-python-client`, `mcp`.

## 23. Hosted service (outline) and the seams kept now

A hosted Friday that others sign up for is a possible later goal. **Kept now, at almost no cost:**

1. `user_id` on every table. Every query filters by it, through `ctx.user_id`, which is always 1 in the personal build.
2. Settings and presets are data in the database, with no per-user files.
3. No module-level mutable state; the engine is pure; solves are functions of a snapshot.
4. `server/auth.py` has one function that resolves a request to a user. It returns 1 in the personal build.
5. The worker interface takes `(user_id, snapshot)`, so it can become a pool with per-user fairness.
6. Portable SQL in application code: standard types, ISO text timestamps, no SQLite-only functions outside migrations. JSON columns are read and written in Python, not queried with SQL JSON functions.
7. Python plugins sit behind `allow_plugins`.

**Needed later (not designed now):**
- real auth (passkeys or OAuth);
- Postgres;
- a worker pool with plan budgets per user (sampler steps are the main cost, and they are counted, so they are easy to meter);
- rate limits;
- onboarding: setup wizard, calendar import, pairwise weight elicitation;
- data export and deletion;
- Google OAuth app verification (Gmail read scopes are restricted and need a security review; Calendar scopes are sensitive);
- monitoring and billing.

---

## 24. Testing, simulator and benchmark

`uv run pytest -q` and `pnpm --dir web test` run everything. No test touches the network.

### 24.1 Unit tests by layer

- **core:** both grid zones across a DST day; series materialization (counts per window, detach, from-date split); quick-add (a table of at least 40 lines with expected fields and spans); settings validation and TOML round-trip; `pace`: dials → scales, the period covering each day, replace and end semantics; recurrence (every shorthand in 6.3, `UNTIL`, every other week, a weekly series across a DST change staying at the same local time, `describe` words); text normalization (a table of ≥ 30 titles including the traces in 6.6, the Roman-numeral guard, whole-word abbreviations, area removal) and similarity pairs; dates (every form in 9.4).
- **estimate:** synthetic histories that hit each step; `estimate_detail` contents; bias cases that should and shouldn't suggest (too few, inconsistent, inside the threshold); accepted corrections don't change later ratios; `assumed` actuals are never used.
- **engine:**
    - every rule type: zero when untriggered, an exact hand-computed value, avoidance when free, and the zone boundary;
    - **kernel exactness (the most important test in the repo):** on random instances of every size class and both grid zones, apply thousands of random moves of every kind, and after each check that the kernel's stage values equal `evaluate()` and its violation counts equal `check()`; one test per rule type with only that rule switched on;
    - every wall W1–W9: no move that breaks it is ever accepted; a protected item never becomes late;
    - construction: honors every wall; zero late on a brute-force-checked set of tiny instances where zero is possible;
    - the deadline fallback model: its stage value for a given plan equals the evaluator's; constraints C1–C8 each tested;
    - sampler: the same snapshot, seed and step budget give the identical plan with 1, 2 and 8 chains' threads; cancellation stops within 50k steps;
    - `why_not` relocation differences equal the evaluator's difference between the two plans;
    - every dial: its factor reaches the rules it should, and a factor of 0 switches the rule off for that day only;
    - allocator pacing and quotas;
    - executor (24.3).
- **planner:** snapshot → build reproduces the same Problem; lock checks; assemble cuts at pins; change list inputs come from the command log.
- **commands:** every command applies, previews (nothing changes), undoes (rows restored), refuses a stale undo, and is idempotent with a key.
- **server:** generated routes match the registry, SSE events fire, worker cancel and restart, job catch-up.
- **web:** `lib/time.ts` geometry (Vitest). Playwright flows:
    - quick-add → row appears → ghost → block;
    - drag → pin → undo;
    - review submit, with a comparison answered;
    - shove with a must-do.
- **learn:** Bradley–Terry recovers planted multipliers on synthetic comparisons; drags weighted ×3; `suggest` mode never changes weights without approval; the state gate stays closed for users without moods; proposals are never added without a yes; a wall never softens without an answer.

### 24.2 Scenario tests (each with its own small rule set)

| # | Setup | Expected |
| --- | --- | --- |
| 1 | A rest-day `time_preference`; the only free time before a hard deadline is on the rest day | Work goes on the rest day; no late work |
| 2 | More work than fits in the horizon | A plan is returned with overflow reported; never infeasible |
| 3 | A locked pin that makes another item late | The lock check names that pin and the extra late hours |
| 4 | A whole-day shove of today; an item due tomorrow 9am with no other time | The shove returns it on the must-do list and changes nothing |
| 5 | Replan with nothing changed | Identical plan; nothing moved |
| 6 | A preferred pin and a slightly cheaper slot elsewhere | The block stays |
| 7 | A one-sitting 2 h item where splitting would be cheaper | One contiguous block; with no 2 h gap, all of it overflows |
| 8 | A target item whose only free slots are expensive | Placed only where the shortfall slope beats the slot price |
| 9 | `batch_by_day` plus a Saturday `time_preference`; three chores | All on Saturday |
| 10 | `late_night`; work that fits before or after 11pm | Before, unless a deadline needs otherwise |
| 11 | A horizon containing a daylight-saving change | That day has 4 more or fewer fine slots; blocks map to the right UTC times |
| 12 | Any plan the scheduler returns | Every rule total from `explain` equals the evaluator's, and the evaluator's stage values equal the kernel's |
| 13 | B depends on A; both fit only in one order | A before B |
| 14 | B after 50% of A with a 1-day lag | B starts ≥ 1 day after half of A is placed |
| 15 | Split item with a 30-min minimum and scattered 15-min gaps | No isolated 15-min pieces |
| 16 | 3 h item; free day; `chunk_cost` on | One chunk, unless a pin forces two |
| 17 | 5 h of deep work; class at 11am; `deep_run` 3 h | Runs on either side of the class; nothing deep > 3 h straight |
| 18 | Reserve 2 h weekday evenings; light load | Evenings keep ≥ 2 h free |
| 19 | Lunch routine 11:30am–2:30pm, 20–45 min, with a busy day | Lunch placed inside the window at ≥ 20 min |
| 20 | 30 h project due in 6 weeks; light near-term load | Quota places about a linear share in this week and next |
| 21 | Running timer past its block's end | The block extends and later blocks reflow |
| 22 | Unreviewed past block, `assume_unreviewed = done` | Counted; review "not done" restores the remaining work |
| 23 | Same snapshot planned twice, with different thread counts | Identical plan |
| 24 | Command, then undo | Database rows identical to before |
| 25 | Open item, light week, Normal pace | Fills free time outside reserve; never above its daily ceiling |
| 26 | Same week, Easy pace | Open item not placed; hard work spread so no day exceeds the even share by more than one chunk |
| 27 | Same week, Push pace | Open item also uses reserve evenings; sleep core untouched |
| 28 | Easy pace, hard work that can't fit in light days | All deadlines met; a pace notice names each overloaded day |
| 29 | `pace easy --for 3d`, then the fourth day | Day 4 uses the default dials; `undo` of the switch restores the earlier period |
| 30 | A long dependency chain (30 items) with zero lateness possible | Construction or repair finds a zero-late plan; no fallback needed |
| 31 | Tight one-sitting packing where only one arrangement is on time | The fallback finds it; its use is reported |
| 32 | An item on time in the start plan; a preference that would pull it past its due | It stays on time (W9) |
| 33 | Overload: more hard work than fits | Every plan valid; lateness no worse than the fallback alone, within the polish tolerance (0.1%, 11.8); per-item lateness reported |

### 24.3 Property tests (Hypothesis)

- **Engine:** every returned plan is valid; never an error without contradictory locks; a protected item is never late; with `lexpolish`, the polish phase never raises wellbeing; explain totals equal the evaluator's.
- **Executor:** EDF feasibility agrees with brute force on small random instances (≤ 6 jobs, enumerated orders); a safe swap never turns feasible into infeasible; slack ≥ 0 iff EDF is feasible.
- **Quick-add:** parse → add → format → parse is stable.

### 24.4 The simulator (`sim/`)

- **`generate_term(config, seed)`** builds a semester:
    - 4 courses with class series;
    - weekly assignments (lengths log-normal), readings, two exams with prep items, one 20-hour project;
    - meals, chores, two habits and one weekly goal;
    - random social events (2–4 evenings a week) and occasional sick days.
- **The simulated user** has hidden per-area duration multipliers, an energy curve, start delays, a skip probability, a probability of taking a safe swap, and noisy reviews.
- **For learning** (M9), simulated users also have hidden true weight multipliers (log-normal, σ 0.6) and a mood chain that rescales some weights. They live Friday's plan by departing from it locally under their true energy, drag in about half the weeks, and answer comparisons by Bradley–Terry on their true energy. Five families: consistent, noisy, moody, missing-feature (a true preference no rule expresses) and adversarial (30% of answers flipped).
- **The loop** drives Friday **through the command registry with a fake clock**, so it exercises the real code paths. It works in 15-minute steps, with morning replans, actions, reviews and nightly jobs.
- **Metrics:** hard deadlines missed, late hours, plan churn (hours moved per day), adherence, plan times, notifications; for learning, held-out comparison accuracy, weight recovery (cosine with the true multipliers), regret (true energy of Friday's plan minus that of the plan best for the user's true weights).

M2–M3 use only the generator (static problems). The full loop arrives in M7 and drives M9.

### 24.5 Benchmark (`tests/bench/`)

Generated snapshots: 20, 40, 60 and 150 items; 14 days; about 15 h of fixed items a week; 3 pins; 5 dependencies; the reference rules; seeds 0–9. Plus adversarial families: tight deadlines, overload (1.6–2.2×), fragmented free time, long dependency chains, many one-sitting items, many pins. Cold and warm (warm = the previous plan plus 2 added and 1 removed item). Results are appended to `results.csv`: machine, idle or loaded, sizes, phase times (construct, repair, fallback, anneal), steps, stage values, fallback used.

**Targets, measured on an idle laptop** (the research measured under heavy load, so these should be met with room to spare):
- cold plan at 60 items p90 ≤ 3 s; warm replan p90 ≤ 1 s;
- construction ≤ 50 ms at 150 items;
- kernel ≥ 300k proposals per second per core;
- allocator ≤ 1 s;
- `now()` and provisional placement ≤ 50 ms at 100 items;
- zero avoidable lateness and zero invalid plans on every benchmark and adversarial instance;
- kernel load from the shipped cache ≤ 2 s.

Always-on targets on a Pi 5 or VM: about 3× those.

---

## 25. Deployment

- **Development:** `uv run fridayd` plus `pnpm --dir web dev` (Vite proxies `/api` and `/events`). `pnpm --dir web build` makes `web/dist`, which `fridayd` serves.
- **The Mac app** is how Friday is installed (3.6). `Mac/build.sh` and `Mac/bundle.sh` build it with its own Python, the server, the website and the compiled planner. `scripts/deploy.sh` builds it and installs it on this Mac, with `friday` and `fridayd` copied to `~/.local/bin`. `scripts/prepare-release.sh` builds a release, signs and notarizes it, and uploads it to the release hub, where it is released to test users or to everyone; Friday's own updater swaps it in (`commands/updates.py`, `Mac/Sources/Updater.swift`). A version is tried first, on a copy of your data, by its own program with `--try` (`sync/trying.py`, `Mac/Sources/Tryout.swift`, `server/tryout.py`): one that doesn't start here, or needs a later macOS, isn't put in, and Settings → Updates says so. The app it replaces is kept until the new one has come up, and comes back after two starts that didn't (`Mac/Sources/Comeback.swift`). The app starts `fridayd` and keeps it running while it runs.
- **iPhone:** the iPhone app (`iPhone/`) links to the Mac's Friday through iCloud (3.6).
- **Linux:** the Linux app (3.6), from its .deb, its .rpm or a line for the terminal; a test user's line carries a pass from their page (`site/join.js`).
- **A phone's browser:** Settings → Phone opens a second listener on the Mac's Tailscale address, and a phone pairs by scanning a QR code (`server/phone.py`).
- **Data** lives in `server.data_dir` (`~/.local/share/friday/`): `friday.db`, `backups/`, `logs/`, `snapshots/` (failed solves) and `secrets.json` (Google tokens). Keys and passwords live in `secrets.toml` beside `friday.toml` (`~/.config/friday/`).
- **Backups:** a nightly SQLite online backup, keeping `jobs.backup_keep` (14). Also a copy from just before each update (`before-update/`), dropped once the new version has come up; when it doesn't, the version before comes back with it, and what the new one had left stays in `put-back/newer/` for two weeks (`core/data_copy.py`, `Linux/start.sh`, `Mac/Sources/Comeback.swift`).
- **Restore** (24 Dec, Settings → Integrations): one of those, or a file you downloaded (`POST /api/backup`, checked before anything else). `commands/restoring.py` brings a copy of it up to this version, backs up how things are now (`backups/before-*.db`, kept as many days as the nights), then swaps the rows in one SQLite transaction on the live database, so cut off anywhere it is the old one or the new. `server/gate.py` keeps commands, jobs, the planner and the placer out meanwhile, and a plan being made from before is let go. `commands/as_now.py` keeps what is true of now: tokens and paired phones, the AI, the phone and webhook settings, what was sent to your calendars (nothing is sent again; they are read again), and every number already given (none is given twice). Only you can do it: no assistant, token or phone.
- **Always-on later:** a Pi 5 or a small Linux VM on the tailnet.
- **Dev note:** keep the repo out of iCloud-synced `~/Documents`, or set `UV_PROJECT_ENVIRONMENT`.

---

## 26. Milestones

Each milestone ends with a gate. Real-use gates are passed by using Friday, not by finishing code.

| # | Milestone | Main tasks | Gate |
| --- | --- | --- | --- |
| M0 | Environment | Repo skeleton (Python and `web/`), `pyproject.toml`, layer test, ruff, Vite + React + TS + Tailwind + shadcn scaffold, `scripts/check.sh` | `scripts/check.sh` green; OR-Tools and numba import; `pnpm build` works |
| M1 | Core | `time` (both zones), `items` (facets, presets, validation), series materialization (pure), `pace` (dials, scales, periods), `recurrence`, `textnorm`, `dates`, `quickadd`, settings models with TOML export/import, `db` and migration 001 | Unit tests green, including DST, recurrence, text normalization and ≥ 40 quick-add cases; the schema creates |
| M2 | Rules, evaluator, kernel | `pwl`; every rule type (12.2) with dial factors and learned multipliers; the evaluator and checker; `compile`; the numba kernel with incremental energy, walls W1–W9 and all 11 moves; static benchmark and adversarial generators | Kernel-vs-evaluator exactness tests green for every rule type and move; every rule type's four tests; kernel speed target |
| M3 | Scheduler | Construction, repair, the CP-SAT deadline fallback, the sampler (schedule, stage policies, chains, tabu finish, step budgets, cancellation), warm replans, `explain` and `why_not`; scenarios 1–19, 23, 25–28, 30–33 | All engine tests; zero avoidable lateness and zero invalid plans on the benchmark and adversarial sets; determinism across thread counts; benchmark targets **on an idle laptop**, recorded with the benchmark's results |
| M4 | Allocator and executor | Allocator, pacing, quotas; executor EDF, slack, swaps, now, provisional | Scenario 20; executor property tests; timing targets |
| M5 | Planner, commands, server, CLI | Snapshot, build, assemble, service; registry with log, undo, preview, idempotency; every command and query in 9.3, including the pace commands; progress model (section 8); shove; triage; explanations; FastAPI from the registry; OpenAPI; SSE; worker supervision; jobs; generated CLI; estimator and bias (6.6) | Scenarios 21, 22, 24, 29; a scripted day through the CLI against a running daemon; cancel and undo work |
| M6 | Web app (usable core) | Everything in section 18 except PWA and push | **Two weeks of real daily use**, with a friction log kept and its top items fixed |
| M7 | Projects and horizon UI; full simulator | Project tree, templates, dependency UI, triage dialog, weekly load view; simulator loop and metrics | This semester's projects and exams planned to their end dates; simulator runs a full term |
| M8 | Notifications and reviews | PWA, Web Push, ntfy, the notify job, actionable notifications, brief, weekly review (notifications were removed on 27 Oct: section 20) | One week with no per-block confirming, and the review done on ≥ 5 of 7 days |
| M9 | Learning | Learned weights, comparisons and query choice, missing-rule proposals, wall questions, the learned profile and digest (21.1–21.6, 21.8); state inference behind its setting (21.3); simulated learning users | On simulated users: held-out accuracy and weight recovery at least as good as section 21 reports; no rule added without a yes; the state gate closed for users without moods. In real use: manual moves trending down |
| M9b | Durations and energy map | **Spec first** (21.7) | Per the spec |
| M10 | Outside world | **Spec first.** Feeds and syllabus, Google, MCP, NL fallback | Per feature, as specified then |
| M11 | Always-on and hardening | Pi 5 or VM, start-at-login units, off-device backups, restore drill | A week unattended |
| M12 | Hosted service | **Spec first** (§23) | — |

---

## 27. Decision log

| Decision | Choice |
| --- | --- |
| Engine shape | Allocator (days, months, an LP) + scheduler (energy sampler with walls, two weeks) + executor (EDF, now) |
| Scheduler | Slot-ownership state, exact compiled energy, walls for every hard rule, earliest-deadline construction, repair, CP-SAT deadline fallback, simulated annealing with 11 chunk moves on parallel chains. Chosen over staged CP-SAT (2–9× too slow, nondeterministic with workers) and over Boltzmann-machine/penalty encodings (never kept the deadline guarantee) |
| Determinism | Seeded chains and step budgets, not time budgets |
| Resolution | 15 min for days 0–6, 30 min after; exact minutes for fixed items |
| Stages | deadlines → wellbeing → preferences; the default `lexpolish` policy searches a 10⁶ : 1000 : 1 weighted energy, then polishes preferences without raising wellbeing. The strictness of "wellbeing first" is a setting, because it is a product choice, not a technical one |
| Item model | One item, eight facets, presets as data; areas and tags instead of a required category |
| Dependencies | Whole or partial, with lag; cycles rejected; enforced in the scheduler and allocator |
| Block shape | Per-chunk cost and minimum chunk restored; consecutive deep work limited; classes and meals act as breaks |
| Sleep | Setting-based core and margin, plus sleep debt from past nights |
| Meals | Elastic routines with windows (no max-gap constraint) |
| Spontaneity | Reserve rules and retroactive logging |
| Far deadlines | Allocator quotas and pacing lines |
| Execution | Plan as budget; safe swaps by EDF; slack escalation; a review of only the gaps, in the Inbox, instead of per-block confirmation |
| Pins | Belong to items, not plans; preferred or locked |
| Commands | One registry generating HTTP, CLI and MCP; preview, undo, actor, idempotency |
| No agent inside | An LLM only proposes, and you confirm: extraction into the Inbox, the calendar sorter, the quick-add fallback, Ask Claude's commands, and event ratings for triage (principle 7) |
| Higher-level control | Four dials (capacity, rest, spread, growth) scaling settings per day; saved paces (Normal default, Easy, Push, your own) are just named dial settings; the current dials needn't match a saved pace; switch for a set time or until changed, then back to the default; no LLM and no suggestions from Friday |
| Fluid side work | `open` amount: fills leftover time with diminishing value per day, scaled by the growth dial; never late, never overflows |
| Settings | Database rows with versions; `friday.toml` for what you set in a file; Python plugins for the personal build |
| Frontend | React + TypeScript + Vite + TanStack Query + Tailwind/shadcn; custom calendar grid |
| Live updates | SSE; scheduler in a worker process with chains as threads; the quick placement in a process of its own after the answer; 3 s debounce; cooperative cancellation |
| Hosting | The Mac app first, with the iPhone app over iCloud and the Linux app; Pi 5 or VM later |
| Published form | Personal build first; hosted service is the eventual target; seams kept now (§23) |
| Learning | Bradley–Terry multipliers from comparisons and drags (drags ×3), prior at the hand-set weights, suggest by default; query-by-committee questions in the review; missing rules proposed, never auto-added; walls never soften silently; inferred state off by default and gated per user. Versioned profile; plans record its version |
| Code style | Readable without many comments; plain, sparse comments about why |

