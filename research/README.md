# Research

The programs, rules and results behind two parts of the app. They are kept as they were used, and are not part of the app.

- `orb`: the test of the Opening Range Breakout on 173 American shares, two indices, gold, silver and oil. Start with `rules.md`. `backtest.py` makes the figures that the app shows. The results are in the `result_*.txt` files: no version had a proven edge after costs. `demo_app.py` lets the code of the app trade older prices in a database of its own.
- `prediction-line`: a prototype of one line for the coming days, made from the models of the Predictions screen. Start with `FINDINGS.md`.

The prices are not here. They belong to IC Markets and Yahoo, and this repository is public. The programs expect them in `data/orb` and `data/prediction-line`, next to a copy of the programs.
