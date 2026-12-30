# Plan: a live record of the prediction line's signals

Status: put off by the user on 30 December 2026. **Nothing is built.** Ask for a yes before starting.

**Aim:** save every signal on the day it appears, outside the app, so that the line can be judged on days nobody has seen. The app stays unchanged.

## What is saved
US100, US500, gold and silver, one line per instrument and trading day, in a file in this folder:
- the close, the chance of each model, the combined chance and the 3-day range
- the state (Buy, Exit, holding, out), the level for the next close, and the result of a finished trade
- the time of recording, and the price at that moment, because nobody can buy at a close that has passed

## Rules
- Lines are only added. Each carries a check code made from the line before, so a changed line is noticed.
- A day without a prediction is written down as missed and never filled in. The line then uses the last prediction, as on holidays.
- Late lines are marked and do not count.
- Guard line 1x, version 1, as in `rules.md` and `line.py`. A change starts a new version with its own results.
- It needs a starting state. Trades open at the start are marked and do not count. Do not carry on from 29 December 2026: work out the state again on the day it starts.

## How it works
- A script reads the live predictions (`study_moments`, `study_predictions`) and the finished daily candles of IC Markets from the database, read-only. It never learns, never places trades.
- The app must be running: it makes the predictions. In Pakistan time they are ready from about 04:45 in winter. The app must be on before 13:00 for all four, or 19:30 for US100 and US500 alone.
- Started by an hourly Windows task (recommended, needs the user's yes), or by a file to double-click.
- The prototype page gets a "Live record" table and fresh levels at each run (`build_ic.py`, `page_ic.html`).

## Checks before it starts
Past days against the prototype; a missed day; a holiday; running twice; a changed old line; the app being off; levels equal to those of `line.py`; nothing in `git status`.

## When to judge
- After 60 trading days: only the practice, meaning missed days, price gaps, and the distance between the close and the real entry. About 11 buys are too few for a win rate: a true 45% could show as 16% to 74%.
- After about 100 finished buys, roughly two years: a first look at the win rate. More indices are faster, but they move together and count for less.

## Other open ideas
- Strength dots from the combined chance (not proven), and a size helper from the distance to the stop
- The Guard line in the app as a trial display, off by default
- Gold: the line was better without the models
- Overnight financing in the results
