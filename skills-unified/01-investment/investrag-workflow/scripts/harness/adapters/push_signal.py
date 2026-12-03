#!/usr/bin/env python3
"""手建正式 Signal 门禁入口。

只接受 KB 正式 signals 目录（``03_memory/signals``）顶层的现存 Markdown，且 frontmatter
必须声明 ``type: signal``；``_archive`` / ``_machine`` 等子目录、链接逃逸和非正式类型一律拒绝。
入口在 runtime 下建独占临时 run 目录、写入 step5_signal.json（artifacts 存 KB 相对路径），
再调用现行 ``feishu_signal_pusher``，复用其评级准入、锁内重读和持久化语义。

强制干跑：``--dry-run`` 显式传给 pusher，不读取也不改写配置文件；配置损坏时仍 rc=1，但只写
审计，不改 frontmatter、不写 sidecar/step6、零外发。干跑不获取 Signal 锁，因此不与正式推送
串行化；并发干跑出现重复审计行属于预期（审计按本次唯一 run_id 定位）。

退出码：业务 veto/defer/skip 默认 0；输入/配置/执行/审计错误非零；``--require-push`` 未真正
发送则非零。``send_failed:*`` 视为明确未送达，可重跑；飞书已受理但 pushed 写回失败、或拿不到
pusher 结构化结果时，标记 manual_verify，入口不会自动重发。
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import tempfile
import uuid
from contextlib import redirect_stdout
from pathlib import Path

import feishu_signal_pusher as pusher
import push_gate as pg

SIGNALS_REL = Path("03_memory/signals")
_FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|$)", re.DOTALL | re.MULTILINE)
_TYPE = re.compile(r"^type:[ \t]*([^\n]*)", re.MULTILINE)


class InputError(Exception):
    pass


def _kb_root() -> Path:
    return Path(os.environ.get("INVESTRAG_KB_ROOT") or "~/INVESTRAG").expanduser().resolve()


def _runtime_root() -> Path:
    # 复用 pusher 的 runtime 解析（含 #201 的 legacy 路径迁移），不另存一份默认值。
    return pg._runtime_root().expanduser().resolve()


def _log_path(runtime: Path) -> Path:
    explicit = os.environ.get("INVESTRAG_PUSH_GATE_LOG")
    return Path(explicit).expanduser().resolve() if explicit else (runtime / "logs/gate_decisions.jsonl")


def _frontmatter_type(text: str) -> str | None:
    match = _FRONTMATTER.match(text)
    if match is None:
        return None
    fields = _TYPE.findall(match.group(1))
    return pg.scalar(fields[0]) if len(fields) == 1 else None


def resolve_signal(raw: str, kb_root: Path) -> Path:
    """相对路径以 KB 根为基准；只放行正式 signals 目录顶层的 type: signal Markdown。"""
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = kb_root / candidate
    resolved = candidate.resolve()
    signals = (kb_root / SIGNALS_REL).resolve()
    if resolved.suffix != ".md":
        raise InputError(f"not a Markdown file: {raw}")
    if resolved.parent != signals:
        raise InputError(f"signal must be a top-level file in {signals}: {raw}")
    if not resolved.is_file():
        raise InputError(f"signal file not found: {raw}")
    try:
        text = resolved.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"signal unreadable as UTF-8: {raw}") from exc
    kind = _frontmatter_type(text)
    if kind != "signal":
        raise InputError(f"frontmatter must declare type: signal (got {kind!r}): {raw}")
    return resolved


def _decision_entry(log_path: Path, run_id: str) -> dict | None:
    """按本次唯一 run_id 精确定位审计行，不依赖日志最后一行（并发会串）。"""
    try:
        with log_path.open(encoding="utf-8") as stream:
            rows = [json.loads(line) for line in stream if line.strip()]
    except (OSError, ValueError):
        return None
    matches = [row for row in rows if isinstance(row, dict) and row.get("run_id") == run_id]
    return matches[-1] if matches else None


def _invoke(signal_path: Path, kb_root: Path, runtime: Path, dry_run: bool) -> tuple[int, dict | None, str]:
    run_id = f"manual-{uuid.uuid4().hex[:16]}"
    relative = signal_path.relative_to(kb_root).as_posix()
    runtime.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="manual-signal-gate-", dir=str(runtime)) as tmp:
        (Path(tmp) / "step5_signal.json").write_text(
            json.dumps({"artifacts": [relative]}, ensure_ascii=False), encoding="utf-8")
        keys = ("INVESTRAG_RUN_DIR", "INVESTRAG_RUNTIME_ROOT", "INVESTRAG_KB_ROOT", "INVESTRAG_RUN_ID")
        saved = {key: os.environ.get(key) for key in keys}
        os.environ.update({"INVESTRAG_RUN_DIR": tmp, "INVESTRAG_RUNTIME_ROOT": str(runtime),
                           "INVESTRAG_KB_ROOT": str(kb_root), "INVESTRAG_RUN_ID": run_id})
        try:
            buffer = io.StringIO()
            with redirect_stdout(buffer):
                rc = pusher.main(["--dry-run"] if dry_run else [])
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
        raw = buffer.getvalue().strip()
    try:
        payload = json.loads(raw) if raw else None
    except ValueError:
        payload = None
    return rc, payload if isinstance(payload, dict) else None, run_id


def run(signal_arg: str, *, dry_run: bool, require_push: bool) -> int:
    kb_root = _kb_root()
    runtime = _runtime_root()
    log_path = _log_path(runtime)
    try:
        signal_path = resolve_signal(signal_arg, kb_root)
    except (InputError, OSError, ValueError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        result = {"verdict": "error", "reason": f"input_error: {exc}", "pushed": False,
                  "decision_id": None, "manual_verify": False, "dry_run": dry_run}
        return _emit(result, signal=None, log_path=log_path, rc=2)
    try:
        rc, payload, run_id = _invoke(signal_path, kb_root, runtime, dry_run)
    except Exception as exc:  # pusher 崩溃时无法判断是否已送达 → 保守要求人工核验
        print(f"pusher failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        result = {"verdict": "unknown", "reason": f"pusher_result_unavailable:{type(exc).__name__}",
                  "pushed": False, "decision_id": None, "manual_verify": True, "dry_run": dry_run}
        return _emit(result, signal=signal_path, log_path=log_path, rc=2)
    if payload is None:
        result = {"verdict": "unknown", "reason": "pusher_result_unavailable:delivery_unknown",
                  "pushed": False, "decision_id": None, "manual_verify": True, "dry_run": dry_run}
        return _emit(result, signal=signal_path, log_path=log_path, rc=2)

    entry = _decision_entry(log_path, run_id)
    decision_id = entry.get("decision_id") if entry else None
    pushed = bool(payload.get("pushed"))
    push_result = str(payload.get("push_result") or "")
    reason = str(payload.get("reason") or payload.get("summary") or "")
    dry_run = bool(payload.get("dry_run"))
    verdict = str(payload.get("verdict") or "unknown")
    if entry:
        verdict = str(entry.get("shadow_verdict") if dry_run else entry.get("final_verdict"))
    manual_verify = bool(push_result.startswith("pushed_flag_write_failed:"))
    if manual_verify:
        reason = ("feishu_accepted_but_pushed_flag_not_saved: verify the receipt manually; "
                  "this entry will not resend automatically")
        rc = rc or 1
    if decision_id is None:
        rc = rc or 1
        reason = f"{reason}; audit row not found for run {run_id}"
    if require_push and not pushed:
        rc = rc or 1
        reason = f"{reason}; --require-push: no message was sent"
    result = {"verdict": verdict, "reason": reason, "pushed": pushed, "decision_id": decision_id,
              "manual_verify": manual_verify, "dry_run": dry_run,
              "skipped": bool(payload.get("skipped")), "run_id": run_id}
    return _emit(result, signal=signal_path, log_path=log_path, rc=rc)


def _emit(result: dict, *, signal: Path | None, log_path: Path, rc: int) -> int:
    payload = {"signal": str(signal) if signal else None, "decision_log": str(log_path), **result, "rc": rc}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return rc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Push one hand-built formal INVESTRAG Signal through the push gate.")
    parser.add_argument("signal", help="Signal Markdown path (relative paths resolve against INVESTRAG_KB_ROOT)")
    parser.add_argument("--dry-run", action="store_true", help="force shadow evaluation; never send")
    parser.add_argument("--require-push", action="store_true", help="exit non-zero unless a message was sent")
    args = parser.parse_args(argv)
    return run(args.signal, dry_run=args.dry_run, require_push=args.require_push)


if __name__ == "__main__":
    sys.exit(main())
