"""Five observed KRX sessions before buy; latest valid report day, then legacy."""
from __future__ import annotations

import json
import math
import pandas as pd

POLICY="latest_5_krx_sessions_v1"
SESSIONS=5


def observed_window(days,buy):
    buy=pd.Timestamp(buy).normalize()
    idx=pd.DatetimeIndex(days)
    previous=idx[idx<buy]
    if len(previous)<SESSIONS:
        raise ValueError("At least five observed KRX sessions before buy are required")
    return previous[-SESSIONS].normalize(),previous[-1].normalize()


def scheduled_window(until):
    """Planning only: use exchange holidays, not weekday arithmetic."""
    import exchange_calendars as xcals
    end=pd.Timestamp(until).normalize()
    cal=xcals.get_calendar("XKRX")
    sessions=cal.sessions_in_range(end-pd.Timedelta(days=45),end)
    if len(sessions)<SESSIONS:
        raise ValueError("KRX calendar does not cover five sessions")
    if sessions.tz is not None:
        sessions=sessions.tz_localize(None)
    return sessions[-SESSIONS].normalize(),sessions[-1].normalize()


def collection_window(original_end,until):
    start,end=scheduled_window(until)
    return max(start,pd.Timestamp(original_end).normalize()+pd.Timedelta(days=1)),end


def daily_targets(records):
    """Latest valid target per broker on a date; median across distinct brokers.

    Missing/nonpositive targets never displace valid targets. Same broker/day:
    greatest numeric report nid wins, avoiding duplicate broker weighting.
    """
    selected={}
    for row in records:
        try:
            target=float(row.get("target_price"))
            date=pd.Timestamp(row["date"]).normalize()
            code=str(row["stock_code"]).zfill(6)
            broker=str(row.get("broker") or "").strip()
            nid=str(row["nid"])
            if pd.isna(date) or not math.isfinite(target) or target<=0 or not broker:
                continue
            key=(code,date,broker)
            order=int(nid)
        except (ValueError,TypeError,KeyError,OverflowError):
            continue
        old=selected.get(key)
        if old is None or order>old[0]:
            selected[key]=(order,target,nid,row.get("company"))
    cols=["stock_code","date","tp_median","n_brokers","nids","company"]
    buckets={}
    for (code,date,broker),(_,target,nid,company) in selected.items():
        buckets.setdefault((code,date),[]).append((target,nid,company))
    return pd.DataFrame([
        dict(stock_code=code,date=date,tp_median=float(pd.Series([r[0] for r in rows]).median()),
             n_brokers=len(rows),nids=sorted([r[1] for r in rows],key=int),company=rows[0][2] or code)
        for (code,date),rows in buckets.items()],columns=cols)


def load_targets(snapshot):
    records={}
    for path in snapshot["compact"]:
        if path.exists():
            with path.open(encoding="utf-8-sig") as stream:
                for line in stream:
                    if line.strip():
                        row=json.loads(line)
                        records[str(row["nid"])]=row
    return daily_targets(records.values())


def latest_rows(targets,names,start,decision,buy):
    if targets is None or targets.empty or start is None:
        return {}
    rows=targets.loc[targets.stock_code.isin(names)&(targets.date>=start)&
                     (targets.date<=decision)&(targets.date<buy)]
    return {r["stock_code"]:r for r in rows.sort_values("date").drop_duplicates("stock_code",keep="last").to_dict("records")}


def summarize(comparison):
    counts={k:0 for k in ("recent_5_sessions","legacy_90d","neutral_missing")}
    for row in comparison:
        source=row.get("report_source")
        if source in counts:
            counts[source]+=1
    return counts
