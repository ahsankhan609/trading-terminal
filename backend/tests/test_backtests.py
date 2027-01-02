"""The results of every version of the rules."""

import json

from macro_terminal import backtests


async def test_every_version_has_its_results(database):
    found = await backtests.versions(database.pool)
    assert [v["version"] for v in found] == list(range(len(found), 0, -1))
    # The one in use has the same trades as the Dashboard.
    newest = found[0]["results"]
    whole = json.loads(await backtests.results(database.pool, "|||"))["total"]
    assert sum(r["trades"] for r in newest) == whole["signals"]
    assert sum(r["won"] for r in newest) == whole["wins"] + whole["halves"]
    # Gold is in Asia in every version, and currency pairs came later.
    asia = [[r for r in v["results"] if r["session"] == "asia"] for v in found]
    assert all(len([r for r in rows if r["first"]]) == 1 for rows in asia)
    assert len(asia[0]) == 2 and len(asia[-1]) == 1


async def test_a_new_backtest_replaces_only_the_version_in_use(database):
    pool = database.pool
    before = await backtests.versions(pool)
    await pool.execute("UPDATE backtests SET rules = 'older'")
    await pool.execute("UPDATE strategy_version_results SET trades = trades + 1, r = 0")
    after = await backtests.versions(pool)
    assert after[0] == before[0]
    assert all(r["r"] == 0 for v in after[1:] for r in v["results"])


async def test_the_history_can_be_read_by_name(database):
    row = await database.pool.fetchrow(
        "SELECT * FROM strategy_history"
        " WHERE version = 9 AND symbol = 'GOLD' AND session = 'asia' AND side = 'buy'"
    )
    assert (row["won"], row["halves"], row["lost"], row["kind"]) == (412, 119, 309, "metal")
    assert row["average"] == row["r"] / (row["won"] + row["lost"]) > 0
    assert row["worst"] < 0 < row["best"]
