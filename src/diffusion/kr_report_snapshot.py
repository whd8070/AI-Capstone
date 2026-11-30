"""Immutable report snapshots, atomic publication and cross-process locks."""
from __future__ import annotations
import hashlib
import io
import json
import os
import re
import shutil
import uuid
from contextlib import contextmanager
from pathlib import Path
import pandas as pd


def root(project):
    return Path(project)/"results"/"kr_report_dashboard"/"report_data"


@contextmanager
def lock(path):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0,2)
        if not stream.tell():
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        try:
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise BlockingIOError("리포트 갱신 작업이 이미 실행 중입니다.") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if os.name=="nt":
                msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else:
                fcntl.flock(stream.fileno(),fcntl.LOCK_UN)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def resolve(project,version):
    if not isinstance(version,str) or not re.fullmatch(r"[0-9a-f]{64}",version):
        raise ValueError("Invalid report snapshot ID")
    folder=root(project)/"snapshots"/version
    meta=json.loads((folder/"metadata.json").read_text(encoding="utf-8"))
    if meta["version"]!=version or not (folder/"consensus.csv").is_file() or not (folder/"compact.jsonl").is_file():
        raise ValueError("Incomplete report snapshot")
    return {**meta,"consensus":folder/"consensus.csv","compact":[folder/"compact.jsonl"]}


def current(project):
    path=root(project)/"current_snapshot.json"
    if not path.exists():
        return None
    return resolve(project,json.loads(path.read_text(encoding="utf-8"))["version"])


def metadata(snap):
    return {k:snap[k] for k in ("version","consensus_sha256","compact_sha256","latest_report_date","rows","report_count")}


def create(project,consensus_bytes,compact_bytes):
    ch,rh=sha(consensus_bytes),sha(compact_bytes)
    version=sha((ch+rh).encode("ascii"))
    dest=root(project)/"snapshots"/version
    if dest.exists():
        return resolve(project,version)
    frame=pd.read_csv(io.BytesIO(consensus_bytes),encoding="utf-8-sig",dtype={"stock_code":str})
    if not {"stock_code","date","tp_median"}.issubset(frame.columns) or frame.empty or frame.duplicated(["stock_code","date"]).any():
        raise ValueError("Invalid consensus snapshot")
    dates=pd.to_datetime(frame.date,errors="raise")
    if dates.isna().any():
        raise ValueError("Invalid consensus dates")
    rows=[json.loads(x) for x in compact_bytes.decode("utf-8-sig").splitlines() if x.strip()]
    ids=[str(x["nid"]) for x in rows]
    if len(set(ids))!=len(ids):
        raise ValueError("Duplicate compact report IDs")
    for row in rows:
        pd.Timestamp(row["date"])
    meta=dict(version=version,consensus_sha256=ch,compact_sha256=rh,
              latest_report_date=str(dates.max().date()),rows=len(frame),report_count=len(rows))
    dest.parent.mkdir(parents=True,exist_ok=True)
    staging=dest.parent/(".staging-"+uuid.uuid4().hex)
    staging.mkdir()
    try:
        (staging/"consensus.csv").write_bytes(consensus_bytes)
        (staging/"compact.jsonl").write_bytes(compact_bytes)
        (staging/"metadata.json").write_text(json.dumps(meta,ensure_ascii=False),encoding="utf-8")
        try:
            staging.rename(dest)
        except OSError:
            if not dest.is_dir():
                raise
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    return resolve(project,version)


def encode_records(records):
    return b"".join((json.dumps(row,ensure_ascii=False,allow_nan=False)+"\n").encode("utf-8") for row in records)


def capture(project,files):
    if files.get("version"):
        return resolve(project,files["version"])
    records={}
    for path in files["compact"]:
        if path.exists():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                if line.strip():
                    row=json.loads(line)
                    records[str(row["nid"])]=row
    return create(project,files["consensus"].read_bytes(),encode_records(records.values()))


def publish(project,frame,records):
    from kr_report_engine import write_json
    snap=create(project,frame.to_csv(index=False).encode("utf-8-sig"),encode_records(records))
    write_json(root(project)/"current_snapshot.json",{"version":snap["version"]})
    return snap
