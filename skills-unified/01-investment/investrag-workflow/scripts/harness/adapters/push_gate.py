"""共享信号解析、门禁判定、frontmatter 更新和决策审计。"""

from __future__ import annotations

import fcntl
import hashlib
import json
import math
import os
import re
import stat
import sys
import uuid
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, time
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from market_data import MarketDataProvider, MarketSnapshot, market_time

DEFAULT_JSON = """{
  "schema_version": "1.0", "config_version": "v1.2.0-default",
  "audit": {"updated_at": "2026-12-03T11:30:00+08:00", "updated_by": "system-default", "change_reason": "v1.2 baseline with approved v1 fixes"},
  "admission": {"allowed_tiers": ["B+", "A-", "A", "A+"], "include_grade_field": true},
  "source_classification": {"tweet_domains": ["x.com", "twitter.com"]},
  "global": {"enabled": true, "dry_run": false, "rollout_pct": 100, "rollout_salt": "push_gate_v1", "fail_closed": true},
  "market_data": {
    "volume_source": "closed_bar_only", "providers": ["tencent_qt", "eastmoney_f50"],
    "kline_min_bars": 30, "kline_max_bars": 500, "request_timeout_sec": 10.0,
    "early_session_guard": {"enabled": true, "start": "09:30", "end": "10:00"}
  },
  "gates": {
    "market_reaction_gate": {
      "mode": "enforce", "tweet_only": true, "invalid_status_action": "veto",
      "allow_statuses": ["unreacted", "unknown"], "defer_statuses": ["gray"],
      "veto_statuses": ["reacting", "overreacted", "digested"],
      "common_thresholds": {
        "reacting_v20_gt": 2.0, "reacting_v20_chg_gt": 3.0,
        "gray_vr_gt": 2.0, "gray_vr_chg_le": null,
        "intraday_5d_reacting_vr_gt": 2.5, "intraday_5d_reacting_chg_gt": 3.0,
        "intraday_5d_gray_vr_gt": 2.0
      },
      "boards": {
        "10cm": {"reacting_chg_gt": 7.0, "gray_chg_gt": 5.0},
        "20cm": {"prefixes": ["30", "68", "43", "83", "87", "88", "92"], "reacting_chg_gt": 12.0, "gray_chg_gt": 7.0}
      },
      "t1_adjudication": {"unreacted_vr_lt": 1.0, "unreacted_chg_lt": 3.0, "max_wait_trading_days": 2}
    },
    "fact_guard_gate": {"mode": "off", "veto_fact_statuses": ["debunked"]}
  }
}"""
ADMITTED_TIERS = {"B+", "A-", "A", "A+"}
SEVERITY = {"allow": 0, "defer": 1, "veto": 2}
STATUS_VERDICT = {"unreacted": "allow", "gray": "defer", "reacting": "veto"}
_FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|$)", re.DOTALL | re.MULTILINE)
_FIELD = re.compile(r"^([a-zA-Z_][\w-]*):[ \t]*([^\n]*)", re.MULTILINE)
_ITEM = re.compile(r"^[ \t]*-[ \t]+([^\n]+)", re.MULTILINE)
_CODE_FIELD = re.compile(r"(?:^|[{,]\s*)code:\s*['\"]?([^,'\"}\s]+)", re.IGNORECASE)
_FLOW_CODES = re.compile(r"(?<![A-Za-z0-9.])(\d{6})(?![A-Za-z0-9.])")
_TICKER = re.compile(r"^(\d{6})(?:\.(SH|SZ|BJ)(?![\w.])|(?=[_\s\],}]|$))|[（(]\s*(\d{6})\s*[）)]", re.IGNORECASE)
_URL = re.compile(r"(?:https?://)?[\w.-]+\.[a-z]{2,}(?::\d+)?/[^\s,\]}>'\"]+", re.IGNORECASE)


def default_config() -> dict:
    try:
        return json.loads(DEFAULT_JSON)
    except json.JSONDecodeError as exc:
        raise RuntimeError("invalid bundled push gate defaults") from exc


def _runtime_root() -> Path:
    root = Path(os.environ.get("INVESTRAG_RUNTIME_ROOT") or os.environ.get("INVESTRAG_RUN_DIR")
                or "~/.local/share/investrag-workflow/data").expanduser().resolve()
    legacy = (Path.home() / ".hermes/workspaces/investrag-workflow/data").resolve()
    if root == legacy or legacy in root.parents:
        print(f"INVESTRAG_RUNTIME_ROOT points to read-only legacy data; using {Path.home() / '.local/share/investrag-workflow/data'}", file=sys.stderr)
        return Path.home() / ".local/share/investrag-workflow/data"
    return root


def _config_path() -> Path | None:
    if explicit := os.environ.get("INVESTRAG_PUSH_GATE_CONFIG"):
        path = Path(explicit).expanduser()
        return path if path.exists() else None
    if os.environ.get("INVESTRAG_RUN_DIR") and not os.environ.get("INVESTRAG_RUNTIME_ROOT"):
        return None
    path = _runtime_root() / "config/push_gate.json"
    return path if path.exists() else None


def _merge_config(default: dict, override: dict, path: str = "") -> None:
    if not isinstance(override, dict):
        raise ValueError(f"{path or 'config'} must be an object")
    for key, value in override.items():
        field = f"{path}.{key}" if path else key
        if key not in default:
            raise ValueError(f"unknown config field {field}")
        expected = default[key]
        if isinstance(expected, dict):
            _merge_config(expected, value, field)
            continue
        if expected is None or type(expected) is float:
            valid = (value is None and expected is None) or (
                isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value))
        elif isinstance(expected, list):
            valid = isinstance(value, list) and all(isinstance(item, str) and item for item in value)
        else:
            valid = type(value) is type(expected) and (not isinstance(value, str) or bool(value.strip()))
        if not valid:
            raise ValueError(f"invalid config field {field}")
        default[key] = value


def _json_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate config key")
    return result


def load_gate_config() -> dict:
    config = default_config()
    path = _config_path()
    if path is not None:
        try:
            raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_json_object)
        except (OSError, ValueError) as exc:
            raise ValueError("push gate config unreadable or invalid JSON") from exc
        if not isinstance(raw, dict) or not isinstance(raw.get("config_version"), str):
            raise ValueError("external config requires config_version")
        _merge_config(config, raw)
    g, market = config["global"], config["market_data"]
    reaction = config["gates"]["market_reaction_gate"]
    guard = market["early_session_guard"]
    statuses = [status for action in SEVERITY for status in reaction[f"{action}_statuses"]]
    if (config["schema_version"] != "1.0" or not 0 <= g["rollout_pct"] <= 100
            or set(config["admission"]["allowed_tiers"]) != ADMITTED_TIERS
            or market["volume_source"] not in ("closed_bar_only", "intraday_snapshot")
            or not 1 <= len(market["providers"]) <= 2
            or len(set(market["providers"])) != len(market["providers"])
            or not set(market["providers"]) <= {"tencent_qt", "eastmoney_f50"}
            or not 22 <= market["kline_min_bars"] <= market["kline_max_bars"] <= 500
            or not 0 < market["request_timeout_sec"] <= 60
            or time.fromisoformat(guard["start"]) >= time.fromisoformat(guard["end"])
            or any(gate["mode"] not in ("enforce", "dry_run", "off") for gate in config["gates"].values())
            or reaction["invalid_status_action"] not in SEVERITY or len(set(statuses)) != len(statuses)
            or any(board["gray_chg_gt"] >= board["reacting_chg_gt"] for board in reaction["boards"].values())
            or not 1 <= reaction["t1_adjudication"]["max_wait_trading_days"] <= 20
            or reaction["t1_adjudication"]["unreacted_vr_lt"] <= 0):
        raise ValueError("push gate config failed validation")
    limits = reaction["common_thresholds"]
    if (min(limits["reacting_v20_gt"], limits["gray_vr_gt"], limits["intraday_5d_gray_vr_gt"]) <= 0
            or limits["intraday_5d_reacting_vr_gt"] < limits["intraday_5d_gray_vr_gt"]):
        raise ValueError("invalid volume thresholds")
    return config


def scalar(raw: str) -> str:
    raw = raw.strip()
    quoted = re.fullmatch(r"(['\"])(.*?)\1(?:[ \t]+#.*)?", raw)
    if quoted:
        return quoted[2]
    return re.split(r"[ \t]+#", raw, maxsplit=1)[0].strip()


def _sections(text: str) -> dict[str, str]:
    fm = _FRONTMATTER.match(text)
    if fm is None:
        return {}
    head = fm[1]
    fields = list(_FIELD.finditer(head))
    if len({field[1] for field in fields}) != len(fields):
        return {}
    return {field[1]: head[field.start(2):fields[i + 1].start() if i + 1 < len(fields) else len(head)]
            for i, field in enumerate(fields)}


def _suffix_for(code: str) -> str | None:
    if code.startswith(("60", "68")):
        return "SH"
    if code.startswith(("00", "30")):
        return "SZ"
    if code.startswith(("43", "83", "87", "88", "92")):
        return "BJ"
    return None


def _items(section: str) -> list[str]:
    if section.lstrip().startswith("["):
        # 逗号分隔 flow list，保留 flow object 的内部逗号。
        return re.findall(r"\{[^}]*\}|\"[^\"]*\"|'[^']*'|[^\[\],\s][^,\]]*", section.strip()[1:-1])
    items = _ITEM.findall(section)
    return items or ([section.strip()] if section.strip() else [])


@dataclass(frozen=True)
class TargetRef:
    code: str
    suffix: str
    board_limit: int


def _targets(sections: dict, prefixes: list[str]) -> tuple[list[TargetRef], list[str]]:
    found: dict[str, TargetRef] = {}
    ignored: list[str] = []
    for section in ("signal_targets", "companies"):
        for item in _items(sections.get(section, "")):
            flow = re.findall(r"\[[^\]]*\]", item)
            if flow:
                values = [value for group in flow for value in _FLOW_CODES.findall(group)]
            else:
                values = []
            # Block-style lists contain their own top-level code fields; scan these independently.
            values.extend(match[1] for match in _CODE_FIELD.finditer(item))
            if not values:
                values = [scalar(item)]
            for value in values:
                match = _TICKER.search(value)
                code = (match[1] or match[3]) if match else ""
                suffix = _suffix_for(code)
                if match and suffix and (not match[2] or match[2].upper() == suffix):
                    found[code] = TargetRef(code, suffix, 20 if code.startswith(tuple(prefixes)) else 10)
                else:
                    ignored.append(value)
        if found:
            break
    return list(found.values()), ignored


@dataclass(frozen=True)
class SignalContext:
    signal_id: str
    signal_path: Path
    signal_date: str | None
    tier: str | None
    source_kind: str
    targets: list[TargetRef]
    ignored_targets: list[str]
    existing_price_status: str | None
    fact_status: str | None
    eval_time: datetime
    frontmatter_valid: bool
    title: str
    pushed: bool
    repush_pending: bool

    @property
    def admitted(self) -> bool:
        return self.frontmatter_valid and self.tier in ADMITTED_TIERS


def build_signal_context(signal_path: Path, text: str, config: dict,
                         now: datetime | None = None) -> SignalContext:
    def value(key: str) -> str | None:
        raw = scalar(sections[key].split("\n", 1)[0]) if key in sections else ""
        return raw if raw.lower() not in ("", "null", "~") else None

    sections = _sections(text)
    signal_date = value("date") or value("created")
    if signal_date:
        try:
            signal_date = (date.fromisoformat(signal_date) if len(signal_date) == 10
                           else datetime.fromisoformat(signal_date).date()).isoformat()
        except ValueError:
            signal_date = None
    tier = value("signal_tier") or value("rating")
    if not tier and config["admission"]["include_grade_field"]:
        tier = value("grade")
    sources = sections.get("sources", "") + "\n" + sections.get("source", "")
    domains = tuple(domain.lower() for domain in config["source_classification"]["tweet_domains"])
    hosts = []
    for link in _URL.findall(sources):
        try:
            hosts.append(urlsplit(link if "://" in link else "https://" + link).hostname or "")
        except ValueError:
            continue
    tweet = any(host == domain or host.endswith("." + domain) for host in hosts for domain in domains)
    prefixes = config["gates"]["market_reaction_gate"]["boards"]["20cm"]["prefixes"]
    targets, ignored = _targets(sections, prefixes)
    status = value("price_status")
    if status is None and "price_status" in sections:
        status = ""  # 显式空值不属于可放行状态。
    return SignalContext(value("signal_id") or signal_path.stem, signal_path.resolve(), signal_date,
                         tier, "tweet" if tweet else "non_tweet" if sources.strip() else "unknown",
                         targets, ignored, status.lower() if status is not None else None,
                         value("fact_status"), market_time(now), bool(sections),
                         value("title") or signal_path.stem, value("pushed") == "true",
                         value("price_status_repush_pending") == "true")


def update_frontmatter(path: Path, fields: Mapping[str, str | None], *, missing_only: bool = False) -> None:
    text = path.read_text(encoding="utf-8")
    fm = _FRONTMATTER.match(text)
    if not fm:
        raise ValueError("signal has no frontmatter")
    head = fm[1]
    for key, value in fields.items():
        pattern = re.compile(rf"^{re.escape(key)}:[^\n]*\n", re.MULTILINE)
        if pattern.search(head):
            if not missing_only:
                head = pattern.sub(f"{key}: {value}\n" if value is not None else "", head, count=1)
        elif value is not None:
            head += f"{key}: {value}\n"
    if head == fm[1]:
        return
    tmp_path = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
            tmp_path = Path(tmp.name)
            tmp_path.chmod(stat.S_IMODE(path.stat().st_mode))
            tmp.write(text[:fm.start(1)] + head + text[fm.end(1):])
        tmp_path.replace(path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


@contextmanager
def signal_lock(path: Path) -> Iterator[None]:
    """Serialize updates and sends for one signal across the two adapters."""
    # Harness exports and the standalone adjudicator share this runtime root in production.
    directory = _runtime_root() / "locks"
    directory.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(os.fsencode(path.resolve())).hexdigest()
    with (directory / key).open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def pending_path(path: Path) -> Path:
    return path.with_name(path.name + ".pending-gray")


def persist_status(ctx: SignalContext, status: str, fail_closed: bool) -> None:
    fields = {"price_status": status, "fact_status": "unverified"}
    if fail_closed:
        fields["price_status_source"] = "fail_closed"
    try:
        update_frontmatter(ctx.signal_path, fields, missing_only=True)
    except (OSError, ValueError):
        if status != "gray":
            raise
        pending_path(ctx.signal_path).write_text(f"gray {ctx.eval_time.isoformat()}\n", encoding="utf-8")


def strongest(verdicts: Iterable[str]) -> str:
    return max(verdicts, key=SEVERITY.__getitem__, default="allow")


def classify_snapshot(snapshot: MarketSnapshot, board: int, cfg: dict) -> tuple[str, str]:
    thresholds = cfg["common_thresholds"]
    levels = cfg["boards"][f"{board}cm"]
    chg, ratio = snapshot.chg_pct, snapshot.vol_ratio
    if snapshot.sealed:
        return "reacting", "sealed_limit_up"
    if chg > levels["reacting_chg_gt"]:
        return "reacting", "reacting_chg_gt"
    if snapshot.vol_metric_kind == "intraday_5d_vr":
        hot_volume = (ratio > thresholds["intraday_5d_reacting_vr_gt"]
                      and chg > thresholds["intraday_5d_reacting_chg_gt"])
        gray_volume = ratio > thresholds["intraday_5d_gray_vr_gt"]
        hot_rule, gray_rule = "intraday_5d_reacting_vr_gt", "intraday_5d_gray_vr_gt"
    else:
        hot_volume = (snapshot.v20 is not None and snapshot.v20 > thresholds["reacting_v20_gt"]
                      and chg > thresholds["reacting_v20_chg_gt"])
        cap = thresholds["gray_vr_chg_le"]
        gray_volume = ratio > thresholds["gray_vr_gt"] and (cap is None or chg <= cap)
        hot_rule, gray_rule = "reacting_v20_gt", "gray_vr_gt"
    if hot_volume:
        return "reacting", hot_rule
    if chg > levels["gray_chg_gt"]:
        return "gray", "gray_chg_gt"
    if gray_volume:
        return "gray", gray_rule
    return "unreacted", "below_reaction_thresholds"


def target_metrics(target: TargetRef, snapshot: MarketSnapshot | None, status: str, reason: str) -> dict:
    metrics = asdict(snapshot) if snapshot else dict.fromkeys(field.name for field in fields(MarketSnapshot))
    return {**metrics, **asdict(target), "target_verdict": status, "rule": reason}


def _market_gate(ctx: SignalContext, cfg: dict, provider: MarketDataProvider,
                 fail_closed: bool, *, collect_all: bool = False) -> tuple[str, str, list[dict], str | None, bool]:
    if ctx.existing_price_status is not None:
        for action in SEVERITY:
            if ctx.existing_price_status in cfg[f"{action}_statuses"]:
                return action, f"price_status={ctx.existing_price_status}", [], None, False
        return cfg["invalid_status_action"], "invalid_price_status", [], None, False
    if cfg["tweet_only"] and ctx.source_kind != "tweet":
        return "allow", "non_tweet_passthrough", [], None, False
    metrics = []
    for target in ctx.targets:
        snapshot = None
        if ctx.signal_date:
            snapshot = provider.get_t0_snapshot(target.code, target.suffix, ctx.signal_date, ctx.eval_time)
        if snapshot is not None:
            status, rule = classify_snapshot(snapshot, target.board_limit, cfg)
        else:
            status, rule = "gray", "no_complete_market_snapshot"
        metrics.append(target_metrics(target, snapshot, status, rule))
        if status == "reacting" and not collect_all:
            break
    actions = [STATUS_VERDICT[row["target_verdict"]] for row in metrics]
    missing = not metrics or any(row["data_source"] is None for row in metrics)
    verdict = strongest(actions or ["defer"])
    if missing and verdict == "defer":
        if fail_closed:
            return "defer", "market_data_unavailable", metrics, "gray", True
        verdict = strongest(STATUS_VERDICT[row["target_verdict"]] for row in metrics if row["data_source"])
        if verdict == "allow":
            return "allow", "market_data_unavailable_fail_open", metrics, None, False
    status = {"allow": "unreacted", "defer": "gray", "veto": "reacting"}[verdict]
    return verdict, f"market_reaction={status}", metrics, status, False


@dataclass(frozen=True)
class GateDecision:
    gate_name: str
    mode: str
    verdict: str
    effective_verdict: str
    reason: str


@dataclass(frozen=True)
class PipelineResult:
    final_verdict: str
    shadow_verdict: str
    triggering_gates: list[str]
    decisions: list[GateDecision]
    targets_metrics: list[dict]
    rollout_bucket: int
    dry_run: bool = False
    status_to_persist: str | None = None
    fail_closed_triggered: bool = False


def rollout_bucket(ctx: SignalContext, config: dict) -> int:
    key = f"{ctx.signal_id}:{config['global']['rollout_salt']}"
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % 100


def is_shadow_run(ctx: SignalContext, config: dict) -> bool:
    g = config["global"]
    return g["dry_run"] or rollout_bucket(ctx, config) >= g["rollout_pct"]


def evaluate_push_gates(ctx: SignalContext, config: dict, provider: MarketDataProvider, *,
                        collect_all: bool = False) -> PipelineResult:
    g = config["global"]
    bucket = rollout_bucket(ctx, config)
    dry_run = is_shadow_run(ctx, config)
    if not ctx.admitted or not g["enabled"]:
        verdict = "allow" if ctx.admitted else "veto"
        name = "global_disabled" if ctx.admitted else "tier_gate"
        decisions = [GateDecision(name, "enforce", verdict, verdict, name)]
        return PipelineResult(verdict, verdict, [name], decisions, [], bucket, dry_run=dry_run)
    decisions, metrics = [], []
    status_to_persist, fail_closed = None, False
    for name, cfg in config["gates"].items():
        mode = cfg["mode"]
        if mode == "off":
            continue
        if name == "market_reaction_gate":
            try:
                verdict, reason, metrics, status, fail_closed = _market_gate(
                    ctx, cfg, provider, g["fail_closed"], collect_all=collect_all)
            except Exception as exc:
                print(f"market gate failed ({type(exc).__name__})", file=sys.stderr)
                fail_closed = g["fail_closed"]
                verdict, reason, status = ("defer", "market_gate_error", "gray") if fail_closed else (
                    "allow", "market_gate_error_fail_open", None)
            if not dry_run and mode == "enforce" and ctx.source_kind == "tweet":
                status_to_persist = status
        else:
            verdict = "veto" if ctx.fact_status in cfg["veto_fact_statuses"] else "allow"
            reason = "veto_fact_statuses" if verdict == "veto" else "fact_status_passthrough"
        effective = verdict if not dry_run and mode == "enforce" else "allow"
        decisions.append(GateDecision(name, mode, verdict, effective, reason))
    final = strongest(d.effective_verdict for d in decisions)
    shadow = strongest(d.verdict for d in decisions)
    triggering = [d.gate_name for d in decisions if d.effective_verdict == final]
    return PipelineResult(final, shadow, triggering, decisions, metrics, bucket, dry_run,
                          status_to_persist, fail_closed)


class DecisionLogger:
    def __init__(self, config: dict, kb_root: Path):
        explicit_path = os.environ.get("INVESTRAG_PUSH_GATE_LOG")
        self.path = Path(explicit_path).expanduser() if explicit_path else _runtime_root() / "logs/gate_decisions.jsonl"
        self.config = config
        self.kb_root = kb_root.resolve()

    def entry(self, ctx: SignalContext, result: PipelineResult, *, pushed: bool,
              event_type: str, push_result: str) -> dict:
        try:
            signal_file = str(ctx.signal_path.relative_to(self.kb_root))
        except ValueError:
            signal_file = ctx.signal_path.name
        return {
            "decision_id": uuid.uuid4().hex, "logged_at": ctx.eval_time.isoformat(),
            "run_id": os.environ.get("INVESTRAG_RUN_ID", ""), "event_type": event_type,
            "config_version": self.config["config_version"], "signal_id": ctx.signal_id,
            "signal_file": signal_file, "signal_date": ctx.signal_date, "tier": ctx.tier,
            "source_kind": ctx.source_kind, "existing_price_status": ctx.existing_price_status,
            "fact_status": ctx.fact_status, "volume_source": self.config["market_data"]["volume_source"],
            "rollout_bucket": result.rollout_bucket, "final_verdict": result.final_verdict,
            "shadow_verdict": result.shadow_verdict, "triggering_gates": result.triggering_gates,
            "fail_closed_triggered": result.fail_closed_triggered, "pushed": pushed,
            "push_result": push_result, "targets_metrics": result.targets_metrics,
            "ignored_targets": ctx.ignored_targets, "gate_decisions": [asdict(d) for d in result.decisions],
        }

    def append(self, ctx: SignalContext, result: PipelineResult, *, pushed: bool,
               event_type: str = "t0_push_gate", push_result: str = "not_attempted") -> bool:
        entry = self.entry(ctx, result, pushed=pushed, event_type=event_type, push_result=push_result)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(entry, ensure_ascii=False, allow_nan=False) + "\n")
        except (OSError, ValueError) as exc:
            print(f"decision log unavailable: {exc}", file=sys.stderr)
            return False
        return True
