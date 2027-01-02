//! The ORB-Trading-Engine: finds the signals and follows the trades, live and for millions of older
//! candles. `orb.py` explains the rules and holds their numbers.
//!
//! It knows no database, no clock and no time zones. Python gives it the candles, the times of the
//! sessions and the numbers of the rules. All times are whole seconds in UTC, and all prices are
//! 64-bit numbers. It is the only place with this logic, so the app and the backtest cannot differ.

use std::panic::{AssertUnwindSafe, catch_unwind};
use std::slice;

/// Instead of a time that is not known.
const NEVER: i64 = i64::MIN;
const PROBLEM: i64 = -1;

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Bar {
    /// When it opened. The prices are those to sell at.
    pub ts: i64,
    pub open: f64,
    pub high: f64,
    pub low: f64,
    pub close: f64,
    pub spread: f64,
}

/// The numbers of the rules. They stand in `orb.py`.
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Numbers {
    /// Length of a candle.
    pub step: i64,
    pub box_candles: i64,
    pub range_candles: i64,
    /// Signals of one session. 0: no limit.
    pub most: i64,
    /// 1: a trade is closed with the session in which it reaches 1R, as the rules want for shares.
    pub day_ends: i64,
    pub target: f64,
    pub emergency: f64,
    pub trail: f64,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Session {
    pub opens: i64,
    pub box_ends: i64,
    pub last_entry: i64,
    pub closes: i64,
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Signal {
    pub number: i64,
    /// 1: buy, -1: sell.
    pub side: i64,
    pub at: i64,
    pub entry: f64,
    pub stop: f64,
    pub target: f64,
    pub box_high: f64,
    pub box_low: f64,
    pub spread: f64,
}

/// What became of a signal. A price that is not known is NaN.
#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct State {
    pub moved_at: i64,
    pub half: f64,
    pub closed_at: i64,
    pub exit: f64,
    /// 0: open, 1: win, 2: half, 3: loss.
    pub result: i64,
    pub r: f64,
    pub ran_at: i64,
    pub trail: f64,
    /// 0: open, 1: stop, 2: emergency, 3: breakeven, 4: trail, 5: session.
    pub ended_by: i64,
}

impl State {
    const OPEN: State = State {
        moved_at: NEVER,
        half: f64::NAN,
        closed_at: NEVER,
        exit: f64::NAN,
        result: 0,
        r: f64::NAN,
        ran_at: NEVER,
        trail: f64::NAN,
        ended_by: 0,
    };
}

#[repr(C)]
#[derive(Clone, Copy, Debug)]
pub struct Trade {
    /// Which of the sessions.
    pub session: i64,
    pub signal: Signal,
    pub state: State,
    /// Reasons to look at it again, added up. 0: none, or it is still open.
    pub doubts: i64,
}

/// How much sooner the levels count than they should, in risks. Only to see what depends on it.
#[derive(Clone, Copy)]
struct Early {
    stops: f64,
    goals: f64,
}

const EXACT: Early = Early {
    stops: 0.0,
    goals: 0.0,
};

/// A difference in price, in risks, that another broker or chart can have.
const HAIR: f64 = 0.02;
/// When the result differs by more than this, in risks, it is another one.
const OTHER: f64 = 0.5;
/// Losses and wins beyond these are unusual.
const LARGE_LOSS: f64 = -2.0;
const LARGE_WIN: f64 = 10.0;
/// A spread that is a large part of the risk.
const COSTLY: f64 = 0.25;
/// A longer pause is the end of a day, and not a candle that is missing.
const LONGEST_HOLE: i64 = 45 * 60;

type Pick = fn(f64, f64) -> f64;

/// As in Python: the first one when they are equal.
fn max(a: f64, b: f64) -> f64 {
    if b > a { b } else { a }
}

fn min(a: f64, b: f64) -> f64 {
    if b < a { b } else { a }
}

/// The average true range. The first candle is only there for its close. Python adds up with a
/// correction for what is lost in rounding (Neumaier), and so does this.
fn usual_range(bars: &[Bar]) -> f64 {
    if bars.len() < 2 {
        return 0.0;
    }
    let (mut total, mut lost) = (0.0f64, 0.0f64);
    for pair in bars.windows(2) {
        let (before, bar) = (pair[0].close, &pair[1]);
        let range = max(bar.high, before) - min(bar.low, before);
        let sum = total + range;
        lost += if total.abs() >= range.abs() {
            (total - sum) + range
        } else {
            (range - sum) + total
        };
        total = sum;
    }
    if lost != 0.0 && lost.is_finite() {
        total += lost;
    }
    total / (bars.len() - 1) as f64
}

/// Go on with an open signal from candle `from`. Those before it are only for the usual range.
/// `ends` are the ends of its session, in order. None: they do not reach far enough.
fn follow(
    n: &Numbers,
    s: &Signal,
    bars: &[Bar],
    from: usize,
    old: &State,
    ends: &[i64],
    early: Early,
) -> Option<State> {
    let buy = s.side > 0;
    let side = s.side as f64;
    let entry = s.entry;
    let risk = (entry - s.stop) * side;
    let one = entry + side * risk;
    let (better, worse): (Pick, Pick) = if buy { (max, min) } else { (min, max) };
    let emergency = entry - side * n.emergency * risk;
    let window = n.range_candles as usize;
    let (mut moved, mut half) = (old.moved_at, old.half);
    let day_ends = n.day_ends != 0;
    let next_end = |ts: i64| ends.get(ends.partition_point(|&end| end <= ts)).copied();
    let mut ran = NEVER;
    let mut until = if day_ends && moved != NEVER {
        next_end(moved - n.step)?
    } else {
        NEVER
    };
    let (mut top, mut trail) = (entry, entry);

    for (i, bar) in bars.iter().enumerate().skip(from) {
        let extra = if buy { 0.0 } else { bar.spread };
        let (opened, close) = (bar.open + extra, bar.close + extra);
        let best = if buy {
            bar.high + extra
        } else {
            bar.low + extra
        };
        let closed = |moved: i64, half: f64, ran: i64, trail: f64, price: f64, by: i64| {
            let mut r = (price - entry) * side / risk;
            if moved != NEVER {
                r = (r + (half - entry) * side / risk) / 2.0;
            }
            let has_run = ran != NEVER;
            let result = if r < 1e-9 {
                3
            } else if has_run {
                1
            } else {
                2
            };
            let trail = if has_run { trail } else { f64::NAN };
            Some(State {
                moved_at: moved,
                half,
                closed_at: bar.ts + n.step,
                exit: price,
                result,
                r,
                ran_at: ran,
                trail,
                ended_by: by,
            })
        };
        if until != NEVER && bar.ts >= until {
            if day_ends && i > 0 {
                // The last candles of the day are missing. Never at the prices of the next day.
                let last = &bars[i - 1];
                let price = last.close + if buy { 0.0 } else { last.spread };
                return closed(moved, half, ran, trail, price, 5).map(|state| State {
                    closed_at: until,
                    ..state
                });
            }
            return closed(moved, half, ran, trail, opened, 5);
        }
        let against = if buy { bar.low } else { bar.high };
        if (against - emergency) * side <= early.stops * risk {
            return closed(
                moved,
                half,
                ran,
                trail,
                worse(bar.open, emergency) + extra,
                2,
            );
        }
        if moved == NEVER && (best - entry) * side >= risk * (1.0 - 1e-9 - early.goals) {
            moved = bar.ts + n.step;
            half = better(opened, one);
            if day_ends {
                until = next_end(bar.ts)?;
            }
        }
        if ran == NEVER && (best - s.target) * side >= -early.goals * risk {
            ran = bar.ts + n.step;
            if until == NEVER {
                until = next_end(bar.ts)?;
            }
        }
        let limit = if moved != NEVER { trail } else { s.stop };
        if (bar.close - limit) * side <= early.stops * risk {
            let by = if moved == NEVER {
                1
            } else if trail == entry {
                3
            } else {
                4
            };
            return closed(moved, half, ran, trail, close, by);
        }
        if until != NEVER && bar.ts + n.step >= until {
            return closed(moved, half, ran, trail, close, 5);
        }
        if ran != NEVER {
            top = better(top, if buy { bar.high } else { bar.low });
            let seen = &bars[(i + 1).saturating_sub(window + 1)..=i];
            trail = better(trail, top - side * n.trail * usual_range(seen));
        }
    }
    let trail = if ran != NEVER { trail } else { f64::NAN };
    Some(State {
        moved_at: moved,
        half,
        ran_at: ran,
        trail,
        ..State::OPEN
    })
}

/// Why a closed trade deserves a second look. The candles are those of `follow`.
fn doubts(
    n: &Numbers,
    s: &Signal,
    state: &State,
    bars: &[Bar],
    from: usize,
    ends: &[i64],
) -> Option<i64> {
    if state.result == 0 {
        return Some(0);
    }
    let (buy, side) = (s.side > 0, s.side as f64);
    let risk = (s.entry - s.stop) * side;
    let mut found = 0;

    // 1: it was decided by a hair. With levels a little nearer or further, it ends differently.
    for (stops, goals) in [(HAIR, 0.0), (-HAIR, 0.0), (0.0, HAIR), (0.0, -HAIR)] {
        let other = follow(n, s, bars, from, &State::OPEN, ends, Early { stops, goals })?;
        if other.result == 0 || (other.r - state.r).abs() > OTHER {
            found |= 1;
        }
    }
    let over = bars.partition_point(|b| b.ts < state.closed_at);
    let path = &bars[from.min(over)..over];
    // 2: one candle touched the emergency stop and 1R or 1.5R. Nobody knows which came first.
    if let Some(last) = path.last().filter(|_| state.ended_by == 2) {
        let best = if buy {
            last.high
        } else {
            last.low + last.spread
        };
        let goal = if state.moved_at == NEVER {
            s.entry + side * risk
        } else {
            s.target
        };
        if state.ran_at == NEVER && (best - goal) * side >= 0.0 {
            found |= 2;
        }
    }
    // 4: candles are missing while it was open.
    if path
        .windows(2)
        .any(|p| (n.step + 1..=LONGEST_HOLE).contains(&(p[1].ts - p[0].ts)))
    {
        found |= 4;
    }
    // 8: a very large loss or win.
    if state.r < LARGE_LOSS || state.r > LARGE_WIN {
        found |= 8;
    }
    // 16: the spread is a large part of the risk.
    if s.spread > COSTLY * risk {
        found |= 16;
    }
    // 32: the candle of the signal closed only a hair outside the box.
    let (edge, close) = if buy {
        (s.box_high, s.entry - s.spread)
    } else {
        (s.box_low, s.entry)
    };
    if (close - edge) * side < HAIR * risk {
        found |= 32;
    }
    Some(found)
}

/// The signals of one session, from its candles so far.
fn signals(
    n: &Numbers,
    when: &Session,
    bars: &[Bar],
    edges: Option<(f64, f64)>,
) -> Option<Vec<Signal>> {
    let from = bars.partition_point(|b| b.ts < when.opens);
    let to = bars.partition_point(|b| b.ts < when.box_ends);
    let first = &bars[from..to];
    let whole = first.len() as i64 >= n.box_candles - 1
        && first.first().is_some_and(|b| b.ts == when.opens)
        && first.last().is_some_and(|b| b.ts == when.box_ends - n.step);
    let (high, low) = match edges {
        Some(edges) => edges,
        None if whole => (
            first
                .iter()
                .skip(1)
                .fold(first[0].high, |top, b| max(top, b.high)),
            first
                .iter()
                .skip(1)
                .fold(first[0].low, |bottom, b| min(bottom, b.low)),
        ),
        None => return Some(vec![]),
    };
    let middle = (high + low) / 2.0;
    let mut found: Vec<Signal> = vec![];
    if high <= low {
        return Some(found);
    }
    let mut earlier = State::OPEN; // what became of the first one
    let (mut ready, mut last) = (true, 0);
    for (i, bar) in bars.iter().enumerate().skip(to) {
        if bar.ts > when.last_entry {
            break;
        }
        if n.most > 0 && !found.is_empty() && earlier.result == 0 && earlier.ran_at == NEVER {
            earlier = follow(
                n,
                &found[0],
                &bars[i..=i],
                0,
                &earlier,
                &[when.closes],
                EXACT,
            )?;
        }
        let side = if bar.close > high {
            1
        } else if bar.close < low {
            -1
        } else {
            0
        };
        if side == 0 {
            ready = true;
            continue;
        }
        if !ready && side == last {
            continue;
        }
        if n.most > 0 && (found.len() as i64 == n.most || earlier.ran_at != NEVER) {
            break;
        }
        (ready, last) = (false, side);
        let way = side as f64;
        let entry = bar.close + if side > 0 { bar.spread } else { 0.0 };
        let risk = (entry - middle) * way;
        found.push(Signal {
            number: found.len() as i64 + 1,
            side,
            at: bar.ts + n.step,
            entry,
            stop: middle,
            target: entry + way * n.target * risk,
            box_high: high,
            box_low: low,
            spread: bar.spread,
        });
    }
    Some(found)
}

/// All signals of many sessions, each followed to its end or to the last candle.
/// `splits` are the first candles after a split of the share: a trade is not followed beyond one.
fn trades(
    n: &Numbers,
    bars: &[Bar],
    sessions: &[Session],
    ends: &[i64],
    splits: &[i64],
) -> Option<Vec<Trade>> {
    let mut found = vec![];
    for (number, when) in sessions.iter().enumerate() {
        let from = bars.partition_point(|b| b.ts < when.opens);
        let to = bars.partition_point(|b| b.ts < when.closes);
        for signal in signals(n, when, &bars[from..to.max(from)], None)? {
            let start = bars.partition_point(|b| b.ts < signal.at);
            let split = splits.get(splits.partition_point(|&s| (s as usize) < start));
            let stop = split.map_or(bars.len(), |&s| s as usize);
            let known = start.saturating_sub(n.range_candles as usize + 1);
            let state = follow(
                n,
                &signal,
                &bars[known..stop],
                start - known,
                &State::OPEN,
                ends,
                EXACT,
            )?;
            let doubts = doubts(n, &signal, &state, &bars[known..stop], start - known, ends)?;
            found.push(Trade {
                session: number as i64,
                signal,
                state,
                doubts,
            });
        }
    }
    Some(found)
}

/// Safety: `data` points to `len` values, or `len` is 0.
unsafe fn many<'a, T>(data: *const T, len: usize) -> &'a [T] {
    if len == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(data, len) }
    }
}

/// Writes what fits and returns how many there are, so that the caller can ask again with more room.
/// Safety: `out` has room for `room` values.
unsafe fn give<T: Copy>(
    found: std::thread::Result<Option<Vec<T>>>,
    out: *mut T,
    room: usize,
) -> i64 {
    let Ok(Some(found)) = found else {
        return PROBLEM;
    };
    for (i, value) in found.iter().take(room).enumerate() {
        unsafe { out.add(i).write(*value) };
    }
    found.len() as i64
}

/// # Safety
/// Every pointer is valid for the length that follows it. `edges` is null, or a high and a low.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn orb_signals(
    numbers: &Numbers,
    session: &Session,
    bars: *const Bar,
    len: usize,
    edges: *const f64,
    out: *mut Signal,
    room: usize,
) -> i64 {
    let bars = unsafe { many(bars, len) };
    let edges = (!edges.is_null()).then(|| unsafe { (*edges, *edges.add(1)) });
    unsafe {
        give(
            catch_unwind(AssertUnwindSafe(|| signals(numbers, session, bars, edges))),
            out,
            room,
        )
    }
}

/// The candles from `from` on. 1: done, -1: a problem.
///
/// # Safety
/// Every pointer is valid for the length that follows it.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn orb_follow(
    numbers: &Numbers,
    signal: &Signal,
    bars: *const Bar,
    len: usize,
    from: usize,
    state: &mut State,
    ends: *const i64,
    ends_len: usize,
) -> i64 {
    let (bars, ends) = unsafe { (many(bars, len), many(ends, ends_len)) };
    match catch_unwind(AssertUnwindSafe(|| {
        follow(numbers, signal, bars, from, state, ends, EXACT)
    })) {
        Ok(Some(next)) => {
            *state = next;
            1
        }
        _ => PROBLEM,
    }
}

/// The doubts about a closed trade, from its first candle `from` on.
///
/// # Safety
/// Every pointer is valid for the length that follows it.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn orb_doubts(
    numbers: &Numbers,
    signal: &Signal,
    bars: *const Bar,
    len: usize,
    from: usize,
    state: &State,
    ends: *const i64,
    ends_len: usize,
) -> i64 {
    let (bars, ends) = unsafe { (many(bars, len), many(ends, ends_len)) };
    match catch_unwind(AssertUnwindSafe(|| {
        doubts(numbers, signal, state, bars, from, ends)
    })) {
        Ok(Some(found)) => found,
        _ => PROBLEM,
    }
}

/// # Safety
/// Every pointer is valid for the length that follows it.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn orb_trades(
    numbers: &Numbers,
    bars: *const Bar,
    len: usize,
    sessions: *const Session,
    sessions_len: usize,
    ends: *const i64,
    ends_len: usize,
    splits: *const i64,
    splits_len: usize,
    out: *mut Trade,
    room: usize,
) -> i64 {
    let (bars, sessions) = unsafe { (many(bars, len), many(sessions, sessions_len)) };
    let (ends, splits) = unsafe { (many(ends, ends_len), many(splits, splits_len)) };
    unsafe {
        give(
            catch_unwind(AssertUnwindSafe(|| {
                trades(numbers, bars, sessions, ends, splits)
            })),
            out,
            room,
        )
    }
}
