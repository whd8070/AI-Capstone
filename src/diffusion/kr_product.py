"""Local, immutable strategy versions and independent product actions.

No Streamlit or market/CLI imports at module load. The caller chooses an action;
saving/loading never runs a backtest, portfolio inference or LLM.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import tempfile
import uuid
from pathlib import Path

import kr_trace as trace
from kr_formula_diag import DEFAULT_FORMULA, diagnose
from kr_formula_survey import DEFAULT_PROFILE, validate_profile, check_expectations
from kr_allocation_policy import validate_min_weight

DEFAULT = dict(id="default", family="default", version=1, parent=None,
               name="기본 균형 전략", formula=DEFAULT_FORMULA,
               profile=DEFAULT_PROFILE.copy(), note="", explanation="기본 MOM·PAIR·REPORT 결합식",
               source="default", created_at=None, min_weight_pct=0.)


def library_root(project):
    return Path(project) / "results" / "kr_report_dashboard" / "strategies"


def _validate(item):
    if not isinstance(item, dict) or not re.fullmatch(r"[0-9a-f]{32}", str(item.get("id", ""))):
        raise ValueError("전략 ID가 유효하지 않습니다.")
    if not re.fullmatch(r"[0-9a-f]{32}", str(item.get("family", ""))):
        raise ValueError("전략 그룹 ID가 유효하지 않습니다.")
    if type(item.get("version")) is not int or item["version"] < 1:
        raise ValueError("전략 버전이 유효하지 않습니다.")
    if not isinstance(item.get("name"), str) or not item["name"].strip() or len(item["name"]) > 80:
        raise ValueError("전략 이름은 1~80자입니다.")
    if not isinstance(item.get("formula"), str) or not 1 <= len(item["formula"]) <= 300:
        raise ValueError("수식 길이는 1~300자입니다.")
    validate_profile(item["profile"])
    item["min_weight_pct"] = validate_min_weight(item.get("min_weight_pct", 0.))
    for key, limit in (("note", 300), ("explanation", 6000)):
        if not isinstance(item.get(key), str) or len(item[key]) > limit:
            raise ValueError("저장된 전략 텍스트가 유효하지 않습니다.")
    return item


def list_versions(project):
    """Metadata only. Corrupt entries are reported, not silently overwritten."""
    out, errors = [dict(DEFAULT, profile=DEFAULT_PROFILE.copy())], []
    for path in sorted(library_root(project).glob("*.json")):
        try:
            row = _validate(json.loads(path.read_text(encoding="utf-8")))
            if path.stem != row["id"]:
                raise ValueError("파일 ID 불일치")
            out.append(row)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            errors.append(path.name + ": " + type(exc).__name__)
    return out, errors


def _stored_id(strategy_id):
    if not isinstance(strategy_id, str) or not re.fullmatch(r"[0-9a-f]{32}", strategy_id):
        raise ValueError("저장된 사용자 전략을 선택하세요. 기본 전략은 삭제할 수 없습니다.")
    return strategy_id


def pinned_ids(project):
    root = library_root(project) / "pins"
    return {x.stem for x in root.glob("*.pin") if re.fullmatch(r"[0-9a-f]{32}", x.stem)}


def ordered_versions(project, rows):
    """Pinned versions first; default then newest unpinned. No selection side effect."""
    pins = pinned_ids(project)
    ordered = sorted(rows, key=lambda x: (x.get("created_at") or "", x["id"]), reverse=True)
    return sorted(ordered, key=lambda x: 0 if x["id"] in pins else 1 if x["id"] == "default" else 2)


def set_pinned(project, strategy_id, pinned):
    with trace.Trace("strategy_pin", {"strategy_id": strategy_id if isinstance(strategy_id,str) and re.fullmatch(r"[0-9a-f]{32}",strategy_id) else "[INVALID ID]",
                                      "pinned": pinned, "surface": "product"}) as tr:
        try:
            uid = _stored_id(strategy_id)
            if type(pinned) is not bool:
                raise ValueError("고정 상태가 유효하지 않습니다.")
            rows, _ = list_versions(project)
            record = next((x for x in rows if x["id"] == uid), None)
            if record is None:
                raise ValueError("저장된 전략을 찾을 수 없습니다.")
            folder = library_root(project) / "pins"
            marker = folder / (uid + ".pin")
            if pinned:
                folder.mkdir(parents=True, exist_ok=True)
                marker.touch(exist_ok=True)
            else:
                marker.unlink(missing_ok=True)
            tr.finish("completed", {**identity(record), "pinned": pinned})
        except ValueError as exc:
            tr.finish("rejected", error=exc)
            raise
        except OSError as exc:
            tr.finish("error", error=exc)
            raise


def delete(project, strategy_id):
    """Remove exactly one visible version; archive it for reproducibility."""
    with trace.Trace("strategy_delete", {"strategy_id": strategy_id if isinstance(strategy_id,str) and re.fullmatch(r"[0-9a-f]{32}",strategy_id) else "default" if strategy_id=="default" else "[INVALID ID]",
                                         "surface": "product"}) as tr:
        try:
            uid = _stored_id(strategy_id)
            rows, _ = list_versions(project)
            record = next((x for x in rows if x["id"] == uid), None)
            if record is None:
                raise ValueError("저장된 전략을 찾을 수 없습니다.")
            root = library_root(project)
            archive = root / "deleted"
            archive.mkdir(parents=True, exist_ok=True)
            target = archive / (uid + ".json")
            if target.exists():
                raise ValueError("삭제 기록이 이미 존재합니다. 파일을 덮어쓰지 않습니다.")
            # Keep the original strategy and version lineage; never remove calculation files.
            os.replace(root / (uid + ".json"), target)
            # Stale pin marker is harmless because archived rows are not listed.
            tr.finish("completed", {**identity(record), "archived": True})
            return record
        except ValueError as exc:
            tr.finish("rejected", error=exc)
            raise
        except OSError as exc:
            tr.finish("error", error=exc)
            raise


def after_delete(state, strategy_id):
    if state.get("product_active", {}).get("id") == strategy_id:
        activate(state, dict(DEFAULT, profile=DEFAULT_PROFILE.copy()))
    if (state.get("product_job") or {}).get("strategy_id") == strategy_id:
        state.pop("product_job", None)


def _archived_versions(project):
    for path in (library_root(project) / "deleted").glob("*.json"):
        try:
            row = _validate(json.loads(path.read_text(encoding="utf-8")))
            if row["id"] == path.stem:
                yield row
        except (OSError, ValueError, TypeError, KeyError):
            continue


def identity(strategy):
    return dict(strategy_id=strategy["id"], strategy_version=strategy["version"],
                formula=trace.formula(strategy["formula"]), surface="product",
                min_weight_pct=strategy.get("min_weight_pct", 0.))


def save(project, name, formula, profile, note="", explanation="", source="manual", parent=None, *, min_weight_pct=0.):
    """Save a new immutable revision; validate with existing production diagnostic."""
    with trace.Trace("strategy_save", {"name": trace.text(name), "formula": trace.formula(formula),
                     "parent_id": parent["id"] if parent else None, "surface": "product",
                     "min_weight_pct": min_weight_pct}) as tr:
        try:
            name, formula = name.strip(), formula.strip()
            if not 1 <= len(name) <= 80 or not 1 <= len(formula) <= 300:
                raise ValueError("전략 이름 1~80자, 수식 1~300자를 입력하세요.")
            profile = validate_profile(profile)
            min_weight_pct = validate_min_weight(min_weight_pct)
            diag = diagnose(formula)
            issues = check_expectations(profile, diag, diagnose(DEFAULT_FORMULA))
            rows, _ = list_versions(project)
            old = next((x for x in rows if parent and x["id"] == parent["id"] and x["id"] != "default"), None)
            if parent and old is None:
                raise ValueError("원본 전략을 찾을 수 없습니다. 새 전략으로 저장하세요.")
            uid = uuid.uuid4().hex
            family = old["family"] if old else uid
            version = max((x["version"] for x in [*rows, *_archived_versions(project)] if x["family"] == family), default=0) + 1
            record = _validate(dict(id=uid, family=family, version=version,
                         parent=old["id"] if old else None, name=name, formula=formula,
                         profile=profile, note=str(note)[:300], explanation=str(explanation)[:6000],
                         source=source if source in ("agent", "rule", "manual", "copy") else "manual",
                         created_at=dt.datetime.now(dt.timezone.utc).isoformat(), min_weight_pct=min_weight_pct))
            root = library_root(project)
            root.mkdir(parents=True, exist_ok=True)
            temp = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=root,
                                                 suffix=".tmp", delete=False) as stream:
                    temp = Path(stream.name)
                    json.dump(record, stream, ensure_ascii=False, indent=2, allow_nan=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temp, root / (uid + ".json"))
            finally:
                if temp is not None and temp.exists():
                    temp.unlink()
            tr.step("diagnosis", trace.diagnostic(diag))
            tr.finish("completed_with_issues" if issues else "completed",
                      {**identity(record), "issues": [trace.text(x) for x in issues]})
            return record, diag, issues
        except (ValueError, TypeError, KeyError) as exc:
            tr.finish("rejected", {"saved": False}, error=exc)
            raise
        except Exception as exc:
            tr.finish("error", {"saved": False}, error=exc)
            raise


def load(project, strategy_id):
    with trace.Trace("strategy_load", {"strategy_id": strategy_id, "surface": "product"}) as tr:
        try:
            rows, _ = list_versions(project)
            record = next((x for x in rows if x["id"] == strategy_id), None)
            if record is None:
                raise ValueError("저장된 전략을 찾을 수 없습니다.")
            diag = diagnose(record["formula"])
            tr.step("diagnosis", trace.diagnostic(diag))
            tr.finish("completed", identity(record))
            return record
        except Exception as exc:
            tr.finish("rejected" if isinstance(exc, ValueError) else "error", error=exc)
            raise


def result_key(strategy, date, settings):
    return (strategy["id"], strategy["formula"], strategy.get("min_weight_pct",0.), str(date), tuple(sorted(settings.items())))


def matching_result(state, key):
    return state.get("product_result") if state.get("product_result_key") == key else None


def activate(state, strategy):
    """Selection is explicit; invalidate prior portfolio when the strategy changes."""
    if state.get("product_active", {}).get("id") != strategy["id"]:
        state.pop("product_result", None)
        state.pop("product_result_key", None)
    state["product_active"] = strategy


def propose(strategy, profile, note, backend, agent):
    action = "formula_proposal" if backend else "formula_rule"
    with trace.Trace(action, {**identity(strategy), "profile": profile,
                     "note": trace.text(note), "backend": backend or "none"},
                     model=agent.MODEL if backend == "claude" else backend or "none",
                     prompt_version=trace.version("kr_formula_prompt.md") if backend else None) as tr:
        result = agent.propose(profile, note, backend=backend) if backend else agent.rule_based(profile)
        observed = trace.proposal(result)
        tr.step("attempts", observed["attempts"])
        tr.step("diagnosis", observed["diag"])
        fallback = bool(backend and observed["source"] == "rule")
        tr.finish("fallback" if fallback else "completed_with_issues" if observed["issues"] else "completed",
                  observed, error="LLM_FALLBACK" if fallback else None)
        return result


def generate(state, strategy, date, settings, engine, project, progress=None, *, report_context=None):
    key = result_key(strategy, date, settings)
    previous = state.pop("product_result", None)
    state.pop("product_result_key", None)  # clear BEFORE call, including interrupted calls
    with trace.Trace("portfolio_generate", {**identity(strategy), "buy_date": str(date), **settings,
                     "previous_buy_date": str(previous["buy_date"]) if previous else None,
                     **({"report_auto":report_context} if report_context else {})}, model="stable") as tr:
        def update(message):
            tr.step("portfolio_progress", trace.text(message))
            if progress:
                progress(message)
        result = engine.portfolio_for_buy_date(project, date, pair_share=.5, report_share=.5,
                                                formula=strategy["formula"], agent="local",
                                                progress=update, min_weight_pct=validate_min_weight(strategy.get("min_weight_pct",0.)),
                                                **({"report_snapshot_id":report_context["report_snapshot_id"]} if report_context else {}), **settings)
        if str(result["buy_date"]) != str(date) or result.get("formula") != strategy["formula"]:
            raise ValueError("계산 결과의 날짜 또는 수식이 요청과 다릅니다.")
        policy_pct = (result.get("allocation_policy") or {}).get("min_weight_pct", 0.)
        if policy_pct != strategy.get("min_weight_pct",0.):
            raise ValueError("계산 결과의 최소 편입 규칙이 요청과 다릅니다.")
        if report_context and (result.get("report_snapshot") or {}).get("version") != report_context["report_snapshot_id"]:
            raise ValueError("계산 데이터 버전이 요청과 다릅니다.")
        state["product_result"], state["product_result_key"] = result, key
        tr.finish("completed", trace.portfolio(result))
        return result


def explain(state, strategy, key, backend, engine, progress=None):
    with trace.Trace("portfolio_ai_explain", {**identity(strategy), "backend": backend,
                     "portfolio": trace.portfolio(matching_result(state, key)) if matching_result(state, key) else None},
                     model=backend, prompt_version={"explanation": trace.version("kr_report_engine.py"),
                                                    "verification": trace.version("kr_report_verification.py")}) as tr:
        result = matching_result(state, key)
        if result is None:
            raise ValueError("현재 전략과 매수일의 포트폴리오를 먼저 생성하세요.")
        def update(message):
            tr.step("explanation_progress", trace.text(message))
            if progress:
                progress(message)
        updated = engine.regenerate_portfolio_explanation(result, backend, progress=update)
        state["product_result"] = updated
        passed = updated.get("agent_used") == backend
        tr.finish("completed" if passed else "fallback", trace.portfolio(updated),
                  error=None if passed else "AI_EXPLANATION_FALLBACK")
        return updated


def research(strategy, start, end, settings, jobs, project, *, max_signals=None, report_context=None):
    with trace.Trace("backtest", {**identity(strategy), "start": str(start), "end": str(end),
                     **settings, "max_signals":max_signals, **({"report_auto":report_context} if report_context else {})}, model="stable") as tr:
        if start >= end:
            raise ValueError("종료일은 시작일보다 뒤여야 합니다.")
        folder, launched = jobs.submit(project, dict(start=str(start), end=str(end), pair_share=.5,
                     report_share=.5, batch=128, sleeves=20, max_signals=max_signals,
                     formula=strategy["formula"], min_weight_pct=validate_min_weight(strategy.get("min_weight_pct",0.)),
                     **({"report_snapshot_id":report_context["report_snapshot_id"]} if report_context else {}),
                     **settings), trace_envelope=tr.record)
        if launched:
            request_id = tr.record["request_id"]
            tr.defer()
        else:
            request = json.loads((Path(folder) / "request.json").read_text(encoding="utf-8"))
            request_id = (request.get("_trace") or {}).get("request_id")
            tr.finish("duplicate", {"launched": False, "existing_request_id": request_id})
        return dict(folder=str(folder), request_id=request_id, strategy_id=strategy["id"],
                    start=str(start), end=str(end), settings=settings.copy(), min_weight_pct=strategy.get("min_weight_pct",0.), max_signals=max_signals)


def research_matches(job, strategy, start, end, settings, *, max_signals=None):
    return bool(job and job["strategy_id"] == strategy["id"] and
                job.get("min_weight_pct",0.) == strategy.get("min_weight_pct",0.) and job.get("max_signals") == max_signals and
                job["start"] == str(start) and job["end"] == str(end) and job["settings"] == settings)
