"""
Energy forecasting (Phase 3B). Pure Python (no numpy dependency), deterministic.

Hourly series in kWh, forecast horizons 1 h, 6 h and 24 h.

Models (all version "1.0"), simplest first, each a baseline for the next:
  persistence             last valid hour (not older than 6 h)
  moving_average_24h      mean of the last 24 valid hours (needs >= 12)
  seasonal_naive_week     the same hour one week earlier
  seasonal_profile        mean of each (day-of-week, hour) slot over the fit window
  exp_smoothing_level     simple exponential smoothing (flat)
  exp_smoothing_seasonal  per-slot exponential smoothing, updated through the history
  regression_schedule_occupancy
                          ridge regression, one model per lead hour, on timetable,
                          calendar, recent level and recent occupancy decisions

Leakage control (structural, not by convention): a predictor is handed a
ForecastContext that contains ONLY the history before the forecast origin,
calendar/timetable features (known in advance) and occupancy decisions up to the
origin. fit() sees only the fitting slice. chronological_split() refuses
overlapping or unordered windows. tests/test_energy_forecast.py mutates data
after the origin and proves forecasts do not change.

Prediction intervals are empirical quantiles of rolling-origin validation
errors and are only produced when at least MIN_INTERVAL_N errors exist.
They are 80 % nominal intervals; their real coverage on held-out data is
measured and reported, never assumed.
"""
from __future__ import annotations

import datetime
import math
from dataclasses import dataclass, field

from .energy_data_service import series_coverage, series_provenance

MODEL_VERSION = "1.0"
HORIZONS = (1, 6, 24)
MIN_INTERVAL_N = 30
INTERVAL_Q = 0.10        # 80 % nominal central interval
MAPE_FLOOR_KWH = 0.05    # MAPE only when every actual is at least this


# ---------------------------------------------------------------- split ----
def chronological_split(n: int, train: int, val: int, test: int) -> dict:
    """Index ranges for hourly data: train | validation | test, strictly ordered
    and non-overlapping. Raises if they do not fit."""
    if min(train, val, test) <= 0 or train + val + test > n:
        raise ValueError("split sizes must be positive and fit inside the series")
    a, b, c = train, train + val, train + val + test
    sp = {"train": (0, a), "validation": (a, b), "test": (b, c)}
    assert sp["train"][1] <= sp["validation"][0] and sp["validation"][1] <= sp["test"][0]
    return sp


# ------------------------------------------------------------- features ----
def hour_features(h: datetime.datetime, session: float) -> list:
    """Calendar + timetable features known in advance: timetabled fraction,
    weekend flag and a one-hot hour of day (operators switch loads at fixed
    clock times, which smooth harmonics cannot represent)."""
    wk = 1.0 if h.weekday() >= 5 else 0.0
    return [session, wk] + [1.0 if h.hour == k else 0.0 for k in range(24)]


@dataclass
class ForecastContext:
    hours: list                    # history hours strictly before the origin
    values: list                   # kWh or None, same length
    session: dict                  # hour -> timetabled fraction (known in advance)
    occ: dict = field(default_factory=dict)   # hour -> OCCUPIED fraction, only hours <= origin

    @property
    def origin(self):
        return self.hours[-1] + datetime.timedelta(hours=1) if self.hours else None

    def valid(self, n=None):
        v = self.values if n is None else self.values[-n:]
        return [x for x in v if x is not None]

    def level24(self):
        v = self.valid(24)
        return sum(v) / len(v) if len(v) >= 6 else None

    def occ_recent(self):
        if not self.hours:
            return None
        o = self.origin
        vals = [self.occ[h] for h in (o - datetime.timedelta(hours=k) for k in range(0, 4)) if h in self.occ]
        return sum(vals) / len(vals) if vals else None

    def target_hours(self, H):
        return [self.origin + datetime.timedelta(hours=k) for k in range(H)]


def make_context(hours, values, upto: int, session: dict, occ_all: dict | None = None) -> ForecastContext:
    """History [0, upto) only. occ is filtered to hours <= origin (the first unseen hour)."""
    h, v = hours[:upto], values[:upto]
    origin = hours[upto - 1] + datetime.timedelta(hours=1)
    occ = {k: x for k, x in (occ_all or {}).items() if k <= origin}
    return ForecastContext(list(h), list(v), session, occ)


def _slot(h):
    return (h.weekday(), h.hour)


# --------------------------------------------------------------- models ----
class Model:
    name = "base"
    version = MODEL_VERSION

    def fit(self, hours, values, session, occ_all=None):
        return None

    def predict(self, state, ctx: ForecastContext, H: int) -> list:
        raise NotImplementedError


class Persistence(Model):
    name = "persistence"

    def predict(self, state, ctx, H):
        last = next((v for v in reversed(ctx.values[-6:]) if v is not None), None)
        return [last] * H


class MovingAverage(Model):
    name = "moving_average_24h"

    def predict(self, state, ctx, H):
        v = ctx.valid(24)
        m = sum(v) / len(v) if len(v) >= 12 else None
        return [m] * H


class SeasonalNaiveWeek(Model):
    name = "seasonal_naive_week"

    def predict(self, state, ctx, H):
        idx = {h: v for h, v in zip(ctx.hours, ctx.values)}
        return [idx.get(t - datetime.timedelta(days=7)) for t in ctx.target_hours(H)]


class SeasonalProfile(Model):
    name = "seasonal_profile"

    def fit(self, hours, values, session, occ_all=None):
        slots, cls = {}, {}
        for h, v in zip(hours, values):
            if v is None:
                continue
            slots.setdefault(_slot(h), []).append(v)
            cls.setdefault((h.weekday() >= 5, h.hour), []).append(v)
        mean = lambda xs: sum(xs) / len(xs)
        return {"slot": {k: mean(x) for k, x in slots.items()}, "cls": {k: mean(x) for k, x in cls.items()}}

    def predict(self, state, ctx, H):
        out = []
        for t in ctx.target_hours(H):
            out.append(state["slot"].get(_slot(t), state["cls"].get((t.weekday() >= 5, t.hour))))
        return out


class ExpSmoothingLevel(Model):
    name = "exp_smoothing_level"
    alpha = 0.3

    def predict(self, state, ctx, H):
        lvl = None
        for v in ctx.values:
            if v is not None:
                lvl = v if lvl is None else self.alpha * v + (1 - self.alpha) * lvl
        return [lvl] * H


class ExpSmoothingSeasonal(Model):
    name = "exp_smoothing_seasonal"
    alpha = 0.4

    def predict(self, state, ctx, H):
        s = {}
        for h, v in zip(ctx.hours, ctx.values):
            if v is None:
                continue
            k = _slot(h)
            s[k] = v if k not in s else self.alpha * v + (1 - self.alpha) * s[k]
        return [s.get(_slot(t)) for t in ctx.target_hours(H)]


def _solve(a, b):
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            return None
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                for k in range(c, n + 1):
                    m[r][k] -= f * m[c][k]
    return [m[i][n] / m[i][i] for i in range(n)]


class RegressionScheduleOccupancy(Model):
    name = "regression_schedule_occupancy"
    ridge = 1.0

    @staticmethod
    def _row(ctx_level, ctx_occ, t, session):
        return hour_features(t, session.get(t, 0.0)) + [ctx_level, ctx_occ]

    def fit(self, hours, values, session, occ_all=None):
        occ_all = occ_all or {}
        n = len(hours)
        models = {}
        for lead in range(1, 25):
            X, y = [], []
            for o in range(24, n - lead + 1):
                ctx = make_context(hours, values, o, session, occ_all)
                lvl, oc = ctx.level24(), ctx.occ_recent()
                tgt = values[o + lead - 1]
                if tgt is None or lvl is None:
                    continue
                X.append(self._row(lvl, 0.0 if oc is None else oc, hours[o + lead - 1], session))
                y.append(tgt)
            if len(X) < 40:
                models[lead] = None
                continue
            k = len(X[0])
            mu = [sum(r[j] for r in X) / len(X) for j in range(k)]
            sd = [max(1e-6, math.sqrt(sum((r[j] - mu[j]) ** 2 for r in X) / len(X))) for j in range(k)]
            Z = [[1.0] + [(r[j] - mu[j]) / sd[j] for j in range(k)] for r in X]
            A = [[sum(z[i] * z[j] for z in Z) + (self.ridge if i == j and i > 0 else 0.0) for j in range(k + 1)] for i in range(k + 1)]
            bvec = [sum(z[i] * t for z, t in zip(Z, y)) for i in range(k + 1)]
            beta = _solve(A, bvec)
            models[lead] = None if beta is None else {"beta": beta, "mu": mu, "sd": sd}
        return models

    def predict(self, state, ctx, H):
        lvl, oc = ctx.level24(), ctx.occ_recent()
        out = []
        for lead, t in enumerate(ctx.target_hours(H), start=1):
            m = state.get(lead) if state else None
            if m is None or lvl is None:
                out.append(None)
                continue
            r = self._row(lvl, 0.0 if oc is None else oc, t, ctx.session)
            z = [1.0] + [(r[j] - m["mu"][j]) / m["sd"][j] for j in range(len(r))]
            out.append(max(0.0, sum(b * x for b, x in zip(m["beta"], z))))
        return out


MODELS = {m.name: m for m in (Persistence(), MovingAverage(), SeasonalNaiveWeek(), SeasonalProfile(),
                              ExpSmoothingLevel(), ExpSmoothingSeasonal(), RegressionScheduleOccupancy())}
BASELINES = ("persistence", "moving_average_24h", "seasonal_naive_week")


# ----------------------------------------------------------- evaluation ----
def rolling_forecasts(model: Model, state, hours, values, session, occ_all, start: int, end: int,
                      step: int = 3, H: int = 24) -> list:
    """Forecast from each origin in [start, end-H] using history [0, origin) only."""
    recs = []
    for o in range(start, end - H + 1, step):
        ctx = make_context(hours, values, o, session, occ_all)
        pred = model.predict(state, ctx, H)
        recs.append({"origin": o, "pred": pred, "actual": values[o:o + H]})
    return recs


def _q(xs, q):
    xs = sorted(xs)
    pos = q * (len(xs) - 1)
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def calibrate_intervals(recs: list, q: float = INTERVAL_Q) -> dict:
    """Empirical error quantiles per lead hour and per horizon total, from
    validation records. An entry is None when fewer than MIN_INTERVAL_N errors exist."""
    out = {"lead": {}, "total": {}}
    for lead in range(1, 25):
        e = [r["actual"][lead - 1] - r["pred"][lead - 1] for r in recs
             if r["pred"][lead - 1] is not None and r["actual"][lead - 1] is not None]
        out["lead"][lead] = {"lo": _q(e, q), "hi": _q(e, 1 - q), "n": len(e)} if len(e) >= MIN_INTERVAL_N else {"n": len(e), "lo": None, "hi": None}
    for H in HORIZONS:
        e = []
        for r in recs:
            p, a = r["pred"][:H], r["actual"][:H]
            if all(x is not None for x in p) and all(x is not None for x in a):
                e.append(sum(a) - sum(p))
        out["total"][H] = {"lo": _q(e, q), "hi": _q(e, 1 - q), "n": len(e)} if len(e) >= MIN_INTERVAL_N else {"n": len(e), "lo": None, "hi": None}
    return out


def horizon_metrics(recs: list, H: int, calib: dict | None = None) -> dict:
    """MAE/RMSE/MAPE of the H-hour total consumption, forecast coverage and
    interval coverage. Origins where the forecast or the actual is incomplete
    are excluded from the error metrics and counted in coverage."""
    pairs, n_orig, n_fc = [], len(recs), 0
    inside = within = 0
    for r in recs:
        p, a = r["pred"][:H], r["actual"][:H]
        has_fc = all(x is not None for x in p)
        n_fc += has_fc
        if has_fc and all(x is not None for x in a):
            P, A = sum(p), sum(a)
            pairs.append((P, A))
            c = (calib or {}).get("total", {}).get(H)
            if c and c["lo"] is not None:
                inside += 1
                within += (P + c["lo"] <= A <= P + c["hi"])
    n = len(pairs)
    if not n:
        return {"horizon_h": H, "n": 0, "origins": n_orig, "forecast_coverage": round(n_fc / n_orig, 4) if n_orig else None,
                "mae": None, "rmse": None, "mape": None, "interval_coverage": None}
    err = [p - a for p, a in pairs]
    mape = None
    if all(a >= MAPE_FLOOR_KWH * H for _, a in pairs):
        mape = sum(abs(p - a) / a for p, a in pairs) / n
    return {"horizon_h": H, "n": n, "origins": n_orig, "forecast_coverage": round(n_fc / n_orig, 4),
            "mae": round(sum(abs(e) for e in err) / n, 4), "rmse": round(math.sqrt(sum(e * e for e in err) / n), 4),
            "mape": None if mape is None else round(mape, 4),
            "interval_coverage": round(within / inside, 4) if inside else None, "interval_n": inside}


# ------------------------------------------------------------- serving ----
def forecast(series: list, model_name: str, H: int, session: dict, occ_all: dict | None = None,
             fit_hours: int | None = None, calib: dict | None = None) -> dict:
    """Forecast the H hours after the end of `series` (hourly buckets from the
    pipeline). The model is fitted on the series itself (or its first fit_hours)."""
    if model_name not in MODELS:
        raise ValueError(f"unknown model {model_name!r}")
    if H not in HORIZONS and not 1 <= H <= 24:
        raise ValueError("horizon must be 1-24 hours")
    hours = [b["hour"] for b in series]
    values = [b["kwh"] for b in series]
    model = MODELS[model_name]
    n_fit = fit_hours or len(series)
    state = model.fit(hours[:n_fit], values[:n_fit], session, occ_all)
    ctx = make_context(hours, values, len(series), session, occ_all)
    pred = model.predict(state, ctx, H)
    window = series[-168:]
    cov = series_coverage(window)
    hourly = []
    for k, (t, p) in enumerate(zip(ctx.target_hours(H), pred), start=1):
        row = {"hour": t.isoformat(), "kwh": None if p is None else round(p, 4)}
        c = (calib or {}).get("lead", {}).get(k)
        if p is not None and c and c["lo"] is not None:
            row["lo"], row["hi"] = round(max(0.0, p + c["lo"]), 4), round(p + c["hi"], 4)
        hourly.append(row)
    total = None if any(p is None for p in pred) else round(sum(pred), 4)
    interval = None
    tc = (calib or {}).get("total", {}).get(H)
    if total is not None and tc and tc["lo"] is not None:
        interval = {"lo": round(max(0.0, total + tc["lo"]), 4), "hi": round(total + tc["hi"], 4), "nominal": 1 - 2 * INTERVAL_Q,
                    "calibration_n": tc["n"]}
    return {"kind": "FORECAST", "model": model.name, "model_version": model.version, "horizon_h": H,
            "origin": ctx.origin.isoformat() if ctx.origin else None, "total_kwh": total, "interval": interval,
            "interval_note": None if interval else "No interval: fewer than %d validation errors or no total available" % MIN_INTERVAL_N,
            "hourly": hourly, "input_coverage_168h": cov, "input_provenance": series_provenance(window),
            "unavailable_reason": None if total is not None else "insufficient valid history for this model"}
