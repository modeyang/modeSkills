"""Optional evidence orchestration, sanitization, and budget degradation.

Issue #143: indices, market breadth, key sectors, and auction sentiment are
concurrently fetched only when adapters with auction calibration are available on
the source. If any adapter times out or fails, it degrades according to the remaining
engine budget, records a gap, and the core auction report exits with code 0.
Missing values remain None (null) and continuous-session fields are dropped.
"""
import threading
import time

CONTINUOUS_FIELDS = {'last_price', 'open_price', 'prev_close', 'latest_price'}

ADAPTERS = (
    ('indices', 'auction_indices', '指数'),
    ('breadth', 'auction_breadth', '全市场宽度'),
    ('sectors', 'auction_sectors', '重点方向'),
    ('sentiment', 'auction_sentiment', '竞价情绪'),
)


def sanitize_evidence(val):
    """Drop continuous session fields and preserve nulls without converting to 0."""
    if isinstance(val, dict):
        return {k: sanitize_evidence(v) for k, v in val.items() if k not in CONTINUOUS_FIELDS}
    if isinstance(val, list):
        return [sanitize_evidence(item) for item in val]
    return val


def _resolve_thread(key, label, thread, results, deadline):
    """Wait for thread until deadline and return (val_or_none, gap_or_none)."""
    timeout = max(0.0, deadline - time.monotonic()) if deadline is not None else None
    thread.join(timeout=timeout)
    if thread.is_alive():
        return None, f'可选证据缺口: {label} 超时（已超剩余预算，未阻塞核心出报）'
    if key in results:
        success, val, err = results[key]
        if success:
            return val, None
        return None, f'可选证据缺口: {label} 接口不可用: {err}'
    return None, f'可选证据缺口: {label} 接口不可用: 未知错误'


def collect_optional_evidence(source, remaining_timeout=None):
    """Concurrently query available optional evidence adapters.

    Only adapters implemented on `source` are called.
    Times out or degrades with gaps according to remaining budget, never failing the core run.
    """
    evidence = {}
    gaps = []
    available = [
        (k, getattr(source, m), lbl)
        for k, m, lbl in ADAPTERS
        if callable(getattr(source, m, None))
    ]
    if not available:
        return evidence, gaps

    if remaining_timeout is not None and remaining_timeout <= 0:
        for key, _, label in available:
            evidence[key] = None
            gaps.append(f'可选证据缺口: {label} 超时（已超剩余预算，未阻塞核心出报）')
        return evidence, gaps

    results = {}
    threads = []
    for key, method, label in available:
        def worker(k=key, m=method):
            try:
                results[k] = (True, sanitize_evidence(m()), None)
            except Exception as exc:
                results[k] = (False, None, exc)

        t = threading.Thread(target=worker, daemon=True)
        threads.append((key, label, t))
        t.start()

    deadline = time.monotonic() + remaining_timeout if remaining_timeout is not None else None
    for key, label, t in threads:
        val, gap = _resolve_thread(key, label, t, results, deadline)
        evidence[key] = val
        if gap:
            gaps.append(gap)

    return evidence, gaps
