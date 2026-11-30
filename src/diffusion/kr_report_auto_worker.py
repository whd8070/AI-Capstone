"""Separate worker with structured stage events, pinned input and atomic publication."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path

import kr_report_auto as auto
import kr_report_snapshot as snapshots
import kr_report_engine as eng
import kr_trace as trace
from kr_report_collection import collection_plan, codex_status, claude_status


def run(project,folder,request):
    cfg=auto.validated(request["config"])
    before=after=None
    plan_before=plan_after=None
    mode=cfg["mode"]
    reason="unknown"
    status="failed"
    def state(**kw):
        eng.write_json(folder/"status.json",{"pid":os.getpid(),**kw})
    with trace.Trace("report_auto_refresh",{"surface":"product","job_id":request["job_id"],
                     "check_id":request["check_id"],"trigger":request["trigger"],"until":request["until"],
                     "strategy_id":request["strategy_id"],"strategy_version":request["strategy_version"],
                     "settings":cfg,"requested_snapshot":request["requested_snapshot"]},
                     model=cfg["backend"] if mode=="ai" else "none",
                     prompt_version=trace.version("kr_report_collection.py")) as tr:
        # The terminal trace retains the full stage history. This separate start
        # event remains available if the process exits before it can finalize.
        with trace.Trace("report_auto_started",{"surface":"product","job_id":request["job_id"],
                         "check_id":request["check_id"],"refresh_request_id":tr.record["request_id"]},
                         model=cfg["backend"] if mode=="ai" else "none") as started:
            started.finish("started",{"until":request["until"],"requested_mode":mode})
        error=None
        try:
            with snapshots.lock(snapshots.root(project)/"collection.lock"):
                before=snapshots.metadata(snapshots.capture(project,eng.report_files(project)))
                try:
                    if auto.config(project)!=cfg or mode=="off":
                        status,reason="skipped","settings_changed"
                    else:
                        state(status="running",stage="planning")
                        plan_before=collection_plan(project,request["until"])
                        tr.step("collection_plan",{k:plan_before[k] for k in ("start","end","can_fetch","already_downloaded","already_extracted","pending_extraction")})
                        if not plan_before["can_fetch"]:
                            status,reason="skipped","base_covers_request"
                        else:
                            if mode=="ai":
                                auth=(codex_status if cfg["backend"]=="codex" else claude_status)()
                                tr.step("ai_connection",{"backend":cfg["backend"],"ready":bool(auth.get("ready")),"state":auth.get("state")})
                                if not auth.get("ready"):
                                    mode="pdf"
                            tr.step("execution_mode",{"requested":cfg["mode"],"actual":mode})
                            stages={"PDF 다운로드":"download","리포트 구조화":"extract","검증 및 컨센서스":"validate_publish"}
                            last_stage=None
                            def progress(stage,message):
                                nonlocal last_stage
                                code=stages.get(stage,"other")
                                tr.step("collection_progress",{"stage":code,"message":trace.text(message)})
                                if code!=last_stage:
                                    state(status="running",stage=code)
                                    last_stage=code
                            eng._refresh_collection_to(project,request["until"],limit=cfg["limit"],max_cost=cfg["max_cost"],
                                 max_tokens=cfg["max_tokens"],download_only=mode=="pdf",backend=cfg["backend"],progress=progress)
                            status="completed"
                            reason="pdf_only_no_ai" if mode=="pdf" and cfg["mode"]=="ai" else "pdf_only" if mode=="pdf" else "validated"
                finally:
                    after=snapshots.metadata(snapshots.capture(project,eng.report_files(project)))
                    plan_after=collection_plan(project,request["until"])
        except BlockingIOError:
            status,reason="skipped","collection_busy"
        except Exception as exc:
            error=exc
            status,reason="failed","collection_error"
        changed=bool(before and after and before["version"]!=after["version"])
        retained=False
        if before:
            try:
                snapshots.resolve(project,before["version"])
                retained=True
            except (OSError,ValueError,KeyError):
                pass
        output=dict(status=status,reason=reason,actual_mode=mode,collection_window={k:(plan_before or {}).get(k) for k in ("start","end","policy")},snapshot_before=before,snapshot_after=after,
                    snapshot_changed=changed,previous_snapshot_retained=retained,
                    pending_before=(plan_before or {}).get("pending_extraction"),
                    pending_after=(plan_after or {}).get("pending_extraction"),
                    downloaded_before=(plan_before or {}).get("already_downloaded"),
                    downloaded_after=(plan_after or {}).get("already_downloaded"),
                    extracted_before=(plan_before or {}).get("already_extracted"),
                    extracted_after=(plan_after or {}).get("already_extracted"))
        tr.finish("error" if status=="failed" else status,output,error=error)
        state(**output,stage="finished",request_id=tr.record["request_id"])
        return output


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--job-dir",required=True,type=Path)
    folder=parser.parse_args().job_dir.resolve()
    project=Path(__file__).resolve().parent
    if folder.parent!=(auto.root(project)/"jobs").resolve():
        raise ValueError("Invalid report job folder")
    request=json.loads((folder/"request.json").read_text(encoding="utf-8"))
    if request["job_id"]!=folder.name:
        raise ValueError("Invalid report job ID")
    run(project,folder,request)


if __name__=="__main__":
    main()
