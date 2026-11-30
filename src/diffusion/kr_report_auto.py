"""On-demand background report refresh; never call CLI without saved opt-in."""
from __future__ import annotations
import datetime as dt
import json
import math
import os
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import kr_trace as trace
import kr_report_snapshot as snapshots

DEFAULT=dict(mode="off",backend="codex",limit=30,max_tokens=250000,max_cost=2.)
KST=dt.timezone(dt.timedelta(hours=9))
COOLDOWN=24*3600


def root(project):
    return snapshots.root(project)/"auto_refresh"


def validated(value):
    if not isinstance(value,dict):
        raise ValueError("Invalid auto refresh settings")
    cfg={**DEFAULT,**value}
    if cfg["mode"] not in ("off","pdf","ai") or cfg["backend"] not in ("codex","claude"):
        raise ValueError("Invalid refresh mode/backend")
    if type(cfg["limit"]) is not int or not 1<=cfg["limit"]<=300:
        raise ValueError("Invalid extraction limit")
    if type(cfg["max_tokens"]) is not int or not 10000<=cfg["max_tokens"]<=2000000:
        raise ValueError("Invalid token limit")
    if type(cfg["max_cost"]) not in (int,float) or not math.isfinite(cfg["max_cost"]) or not .1<=cfg["max_cost"]<=100:
        raise ValueError("Invalid cost limit")
    return {k:cfg[k] for k in DEFAULT}


def config(project):
    path=root(project)/"settings.json"
    try:
        return validated(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else DEFAULT.copy()
    except (OSError,ValueError,TypeError):
        return DEFAULT.copy()


def save_config(project,value):
    from kr_report_engine import write_json
    cfg=validated(value)
    with trace.Trace("report_auto_settings",{"surface":"product","previous":config(project),"requested":cfg}) as tr:
        write_json(root(project)/"settings.json",cfg)
        tr.finish("completed",cfg)
    return cfg


def latest(project):
    try:
        pointer=json.loads((root(project)/"latest.json").read_text(encoding="utf-8"))
        uid=pointer["job_id"]
        if not re.fullmatch(r"[0-9a-f]{32}",uid):
            return {}
        folder=root(project)/"jobs"/uid
        request=json.loads((folder/"request.json").read_text(encoding="utf-8"))
        path=folder/"status.json"
        state=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        pid_path=folder/"pid"
        if pid_path.exists():
            state.setdefault("pid",int(pid_path.read_text()))
        return {**request,**state}
    except (OSError,ValueError,KeyError,TypeError):
        return {}


def running(state):
    if state.get("status","queued") not in ("queued","running") or not state.get("job_id"):
        return False
    if time.time()-state.get("started",0)<30:
        return True
    try:
        import psutil
        pid=int(state.get("pid",0))
        cmd=" ".join(psutil.Process(pid).cmdline()) if pid>0 else ""
        return "kr_report_auto_worker.py" in cmd and state["job_id"] in cmd
    except Exception:
        return False


def decision(cfg,formula,until,original_end,prior,*,fetch=True,smoke=False,now=None):
    from kr_formula import used_variables
    if cfg["mode"]=="off": return "disabled"
    if not fetch: return "remote_fetch_disabled"
    if smoke: return "quick_check"
    if "report" not in used_variables(formula): return "report_not_used"
    if until<=original_end: return "base_covers_request"
    if running(prior): return "already_running"
    if prior.get("job_id") and (now if now is not None else time.time())-prior.get("started",0)<COOLDOWN:
        return "daily_budget_cooldown"
    return "needed"


def spawn(project,folder):
    flags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name=="nt" else 0
    return subprocess.Popen([sys.executable,str(Path(project)/"kr_report_auto_worker.py"),"--job-dir",str(folder)],
          cwd=str(project),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
          creationflags=flags,start_new_session=os.name!="nt")


def prepare(project,strategy,date,trigger,*,fetch=True,smoke=False):
    """Pin the calculation snapshot BEFORE queueing refresh; return without waiting."""
    import pandas as pd
    import kr_report_engine as eng
    cfg=config(project)
    until=min(date-dt.timedelta(days=1),dt.datetime.now(KST).date()-dt.timedelta(days=1)).isoformat()
    with trace.Trace("report_auto_check",{"surface":"product","trigger":trigger,
                     "strategy_id":strategy["id"],"strategy_version":strategy["version"],
                     "requested_date":str(date),"until":until,"settings":cfg,"fetch":fetch,"smoke":smoke}) as tr:
        try:
            snap=snapshots.capture(project,eng.report_files(project))
            meta=snapshots.metadata(snap)
            tr.step("calculation_snapshot",meta)
        except Exception as exc:
            tr.finish("error",{"reason":"snapshot_unavailable"},error=exc)
            raise
        out={"check_id":tr.record["request_id"],"report_snapshot_id":snap["version"],"job_id":None}
        try:
            with snapshots.lock(root(project)/"schedule.lock"):
                original=pd.read_csv(eng.report_files(project)["original"],encoding="utf-8-sig",usecols=["date"])
                original_end=str(pd.to_datetime(original.date,errors="raise").max().date())
                prior=latest(project)
                reason=decision(cfg,strategy["formula"],until,original_end,prior,fetch=fetch,smoke=smoke)
                if reason=="needed":
                    from kr_report_recency import collection_window, POLICY
                    start,end=collection_window(original_end,until)
                    out["collection_window"]={"start":str(start.date()),"end":str(end.date()),"policy":POLICY}
                    if start>end:
                        reason="base_covers_request"
                if reason!="needed":
                    out.update(reason=reason,job_id=prior.get("job_id") if reason=="already_running" else None)
                    tr.finish("skipped",{**out,"original_end":original_end})
                    return out
                uid=uuid.uuid4().hex
                folder=root(project)/"jobs"/uid
                folder.mkdir(parents=True)
                request=dict(job_id=uid,check_id=out["check_id"],until=until,config=cfg,
                             started=time.time(),strategy_id=strategy["id"],strategy_version=strategy["version"],
                             trigger=trigger,requested_snapshot=meta,collection_window=out["collection_window"])
                eng.write_json(folder/"request.json",request)
                eng.write_json(root(project)/"latest.json",{"job_id":uid})
                try:
                    proc=spawn(project,folder)
                    (folder/"pid").write_text(str(proc.pid),encoding="ascii")
                except OSError:
                    eng.write_json(folder/"status.json",{"status":"failed","reason":"launch_failed"})
                    raise
                out.update(reason="queued",job_id=uid)
                tr.finish("queued",out)
        except BlockingIOError:
            out["reason"]="scheduler_busy"
            tr.finish("skipped",out)
        except Exception as exc:
            out["reason"]="schedule_error"
            tr.finish("error",out,error=exc)
        return out
