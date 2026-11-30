"""Keep UI polling on caller thread; worker never accesses Streamlit state."""
from concurrent.futures import ThreadPoolExecutor
from queue import Queue, Empty
import re
import time

PORTFOLIO = ("시세 및 거래일 확인", "모델·피처 준비", "시나리오 생성·비중 계산",
             "리포트 근거·로컬 설명", "결과 저장")


def phase(kind, message):
    if kind == "portfolio":
        for i, tokens in enumerate((("시세", "거래일"), ("모델", "피처"), ("시나리오", "최적화"),
                                    ("리포트", "로컬 해설"), ("저장",))):
            if any(token in message for token in tokens):
                done = i + int("완료" in message)
                return f"{i+1}/5 · {PORTFOLIO[i]}", done, 5
        return "계산 준비", 0, 5
    match = re.search(r"(\d+)/3", message)
    if match:
        n = int(match.group(1))
        stage = "독립 검증" if "검증" in message else "AI 설명 생성"
        return f"시도 {n}/3 · {stage}", (n-1)*2 + int("검증" in message), 6
    return "AI 분석 준비", 0, 6


def run(work, render, kind, interval=.5):
    """work(report) runs synchronously from user's perspective; render on UI thread.
    Do not fake time-based percent. Join on interrupted UI execution so a new
    request cannot overlap this worker merely because of a rerun.
    """
    queue = Queue()
    started = changed = time.monotonic()
    message = ""
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(work, queue.put)
        while True:
            try:
                while True:
                    message = queue.get_nowait()
                    changed = time.monotonic()
            except Empty:
                pass
            now = time.monotonic()
            label, done, total = phase(kind, message)
            render(label, done, total, now-started, now-changed, message)
            if future.done():
                return future.result()
            time.sleep(interval)
