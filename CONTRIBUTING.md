# Contributing to Friday

Thanks for wanting to help. Friday is a calendar and to-do app that decides when things get done, running entirely on
your own computer.

- **Start from an issue.** Say what you'd change and why before writing much code, so we agree on the direction.
- **Work on a fork, open a pull request.** Contributors don't push to `main`: each change arrives as a pull request,
  the checks (`.github/workflows/checks.yml`) run on it, and the owner reviews it before it's merged. (The owner can
  push to `main` directly.)
- **Run the checks yourself first:** `scripts/check.sh` (setting up Python, `uv` and `pnpm` is in the README's
  "Building it yourself").
- **Tests come first, with every change**: tests written from what it should do, tests of how it works inside, and,
  where it crosses the server, a test through the whole system, written and seen to fail before the code; then the
  code; then the tests green. `TESTING.md` has the steps for a bug fix and for a feature or change.
- **After a change to how something looks**, look at it at a laptop's width and a phone's, and run the layout check:
  `cd web && npx vite build && node scripts/overflow-check.mjs` (add `--shots <folder>` for a picture of each page it
  finds something on). It serves the lived-in sample, opens every page, panel and dialog in headless Chrome at 1440 and
  390 wide, and lists text or boxes that run past the box they sit in (`scripts/overflow-detect.js`), exiting 1 if
  any do. It needs Google Chrome (or `CHROME=/path/to/chrome`) and takes a few minutes, so it isn't part of
  `scripts/check.sh`.
- **Style** is in `DESIGN.md` §4.4: names that explain the code, short functions, comments that say why.

Anyone can contribute, with nothing to sign. Friday's code is under the PolyForm Noncommercial License 1.0.0
(`LICENSE`), so nobody may build on it and make money from it. **By opening a pull request you agree that your
contribution is licensed under those terms, and that Ruben Hayrapetyan may also use, license and sell it commercially
as part of Friday.**
