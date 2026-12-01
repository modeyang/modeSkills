#!/usr/bin/env python3
"""A-share auction engine: trading-day gate -> final auction snapshot -> artifacts."""
import argparse
import concurrent.futures
import datetime as dt
import json
import math
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

import datasource
import deliver
import evidence
import holdings
import metrics
import premarket
import render
import universe

SCHEMA_VERSION = render.SCHEMA_VERSION
SKILL_DIR = Path(__file__).resolve().parents[1]
# Engine data-stage budget (spec: <=1.5s); Feishu delivery is network I/O inside the
# 10s flow budget, so it is not counted here and is marked separately in `delivery`.
BUDGET_MS = 1500

EXIT_OK = 0
EXIT_NOT_TRADING_DAY = 2
EXIT_UNIVERSE = 3
EXIT_UPSTREAM = 4
EXIT_CONTRACT = 5
EXIT_DELIVERY = 6


def failure(code, message, status, gaps=None):
    # The JSON envelope on stdout stays machine-readable; the human marker goes to stderr.
    print(f'❌ {code}: {message}', file=sys.stderr)
    envelope = {'ok': False, 'code': code, 'message': message}
    if gaps:
        # A failed run still reports what was missing, so the gap is diagnosable, not silent.
        envelope['gaps'] = list(gaps)
    print(json.dumps(envelope, ensure_ascii=False))
    return status


def stage_ms(started):
    """Wall time since `started`, in whole milliseconds (0 stays 0, never None)."""
    return int(round((time.monotonic() - started) * 1000))


def budget(started, stages=None):
    """Engine data-stage wall time, honestly marked over budget instead of rounded down."""
    # Ceiling keeps any measurable run at >=1ms, so a 0ms budget cannot round the overrun away.
    elapsed_ms = math.ceil((time.monotonic() - started) * 1000)
    return {'elapsed_ms': elapsed_ms, 'budget_ms': BUDGET_MS,
            'budget_status': 'over' if elapsed_ms > BUDGET_MS else 'ok',
            'stages': stages or {'fetch_ms': None, 'render_ms': None, 'delivery_ms': None}}


def parse_codes(values):
    codes = []
    for value in values:
        for token in value.replace('\n', ',').split(','):
            token = token.strip()
            if token and token not in codes:
                codes.append(token)
    return codes


def collect_codes(args):
    codes = parse_codes(args.codes or [])
    for path in args.codes_file or []:
        try:
            codes.extend(parse_codes([Path(path).read_text(encoding='utf-8')]))
        except OSError as exc:
            raise ValueError(f'codes file {path}: {exc}') from exc
    return list(dict.fromkeys(codes))


def prior_trading_day(calendar, today):
    """Latest calendar day strictly before today -> date, or None. Malformed entries are skipped."""
    earlier = [day for day in calendar
               if isinstance(day, str) and len(day) == 8 and day.isdigit()
               and day < today.strftime('%Y%m%d')]
    if not earlier:
        return None
    latest = max(earlier)
    return dt.date(int(latest[:4]), int(latest[4:6]), int(latest[6:]))


def load_benchmark(source, prior):
    """Prior-day auction benchmark as context; failure is a gap, never an invented baseline."""
    if prior is None:
        return None, ['竞价基准缺口: market calendar 无早于目标日的交易日，未提供前一日基准']
    try:
        raw = source.auction_benchmark(prior.isoformat())
    except datasource.SourceError as exc:
        return None, [f'竞价基准缺口: {exc}（未编造前一日基准）']
    context, gaps = metrics.benchmark_context(raw, prior.isoformat())
    if not context['item_count']:
        gaps.append(f'竞价基准缺口: {prior.isoformat()} 返回 0 条，未编造基准')
    return context, gaps


def load_ladder(source):
    """Raw ladder window; a failure is a gap, never a zero baseline."""
    try:
        return source.limit_up_ladder(), []
    except datasource.SourceError as exc:
        return None, [f'连板梯队缺口: {exc}（未编造连板高度）']


def prior_ladder(prior, raw, gaps):
    """Prior-day 连板高度/梯队/延续率 from the already-fetched window; absent data is a gap."""
    if prior is None:
        return None, list(gaps) + ['连板梯队缺口: market calendar 无早于目标日的交易日，'
                                                      '未提供前一日连板基准']
    if raw is None:
        return None, list(gaps)
    baseline, baseline_gaps = metrics.ladder_baseline(raw, prior.isoformat())
    return baseline, list(gaps) + baseline_gaps


def background(function, *args):
    """Start an independent upstream read in a daemon thread so it overlaps the gate."""
    future = concurrent.futures.Future()

    def worker():
        try:
            future.set_result(function(*args))
        except BaseException as exc:  # re-raised in the caller's thread
            future.set_exception(exc)

    threading.Thread(target=worker, daemon=True).start()
    return future


def await_bounded(future, deadline, label):
    """Wait for a context read only until `deadline`; a timeout is a gap, never invented data."""
    timeout = None if deadline is None else max(0.0, deadline - time.monotonic())
    try:
        return future.result(timeout=timeout)
    except concurrent.futures.TimeoutError:
        return None, [f'{label}缺口: 超过引擎 {BUDGET_MS}ms 预算未返回，'
                      f'按剩余预算放弃等待（未编造数据）']


def stale(context, prior):
    """True when a premarket handoff block does not describe `prior`."""
    date = (context or {}).get('date')
    return (prior is None or not isinstance(date, str)
            or date.replace('-', '') != prior.strftime('%Y%m%d'))


def fetch_inputs(source, codes, calendar, today, pre_benchmark=None, deadline=None):
    """Final snapshot plus prior benchmark; the benchmark wait is capped by the budget.

    The snapshot is the core product and keeps its own upstream timeout; a slow
    benchmark only becomes a gap, so it can never delay a usable terminal report.
    """
    prior = prior_trading_day(calendar, today)
    benchmark_read = (None if pre_benchmark is not None
                      else background(load_benchmark, source, prior))
    snapshot = source.auction_final(codes)
    if pre_benchmark is not None:
        benchmark, benchmark_gaps = pre_benchmark, []
    else:
        benchmark, benchmark_gaps = await_bounded(benchmark_read, deadline, '竞价基准')
    return snapshot, (benchmark, benchmark_gaps), prior


def build_result(today, snapshot, codes, request, assembled=None, holdings_note=None,
                 benchmark=None, benchmark_gaps=(), run_started_at=None, ready_at=None):
    """Clock fields default to the run start for replays (fixtures/tests) with no clock."""
    assembled_at = render.as_of_from_snapshot(snapshot)
    observed_at = render.observed_from_snapshot(snapshot)
    run_started_at = run_started_at or assembled_at
    ready_at = ready_at or run_started_at
    quotes: list[dict] = [dict(quote, derived=metrics.derive(quote))
                          for quote in snapshot['items']]
    seen: set = {quote.get('thscode') for quote in quotes}
    missing = [f'{code} 未返回竞价数据' for code in codes if code not in seen]
    entries: list[dict]
    if assembled is None:
        entries = [{'ticker': quote.get('ticker'), 'name': quote.get('name'),
                    'thscode': quote.get('thscode'), 'source_roles': ['explicit']}
                   for quote in quotes]
        source, gaps = {'kind': 'explicit'}, missing
        grouping = {}
    else:
        names = {quote.get('thscode'): quote.get('name') for quote in quotes}
        entries = [dict(row, name=row['name'] or names.get(row['thscode']))
                   for row in assembled['universe']]
        source, gaps = assembled['source'], assembled['gaps'] + missing
        grouping = assembled.get('grouping') or {}
    sector_groups, sector_gaps = metrics.sector_groups(quotes, grouping)
    risk_codes = {row['thscode'] for row in entries if 'risk' in row['source_roles']}
    notes = holdings_note or {}
    # 读取器回退成功不算报告级缺口（'持仓腿 …' 前缀留在 note），但口径与不一致缺口必须进报告。
    holdings_gaps = [gap for gap in notes.get('gaps') or []
                     if not gap.startswith('持仓腿')] if notes.get('source') \
        else list(notes.get('gaps') or [])
    gaps = gaps + sector_gaps + list(benchmark_gaps) + holdings_gaps
    cause = render.degraded_cause(observed_at, assembled_at, run_started_at, ready_at)
    return {
        'schema_version': SCHEMA_VERSION,
        'target_date': today.isoformat(),
        'observed_at': observed_at.isoformat() if observed_at else None,
        'assembled_at': assembled_at.isoformat(),
        'run_started_at': run_started_at.isoformat(),
        'artifact_ready_at': ready_at.isoformat(),
        'send_requested_at': None,
        'server_confirmed_at': None,
        'stage': 'final',
        'data_status': snapshot['data_status'],
        'degraded': cause is not None,
        'degraded_cause': cause,
        'report_kind': 'diagnostic' if cause is not None else 'first_report',
        'request': request,
        'universe': entries,
        'universe_source': source,
        'quotes': quotes,
        'sector_groups': sector_groups,
        'sentiment': metrics.sentiment(quotes),
        'benchmark': benchmark,
        'recheck_anchors': metrics.recheck_anchors(quotes, risk_codes),
        'holdings_note': notes,
        'gaps': gaps,
        'forecast': metrics.derive_forecast(
            quotes,
            benchmark=benchmark,
            sector_groups=sector_groups,
            sentiment=metrics.sentiment(quotes),
            universe=entries,
            observed_at=observed_at),
    }


def diagnostic_record(today, code, message, gaps, started_at):
    """Local-only evidence for a run that produced nothing reportable (never sent)."""
    return {'schema': 'engine-diagnostic/1', 'target_date': today.isoformat(),
            'generated_at': started_at.isoformat(), 'code': code, 'message': message,
            'gaps': list(gaps or []), 'delivery': 'disabled'}


def write_diagnostic(out_dir, record):
    """Write diagnostic.json once; a write failure never masks the primary failure."""
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / 'diagnostic.json'
        with open(path, 'x', encoding='utf-8') as handle:
            json.dump(record, handle, ensure_ascii=False, indent=2)
        return path
    except (FileExistsError, OSError):
        return None


def diagnose_and_fail(out_dir, today, started_at, code, message, status, gaps=None):
    """Record the failure locally, then exit: no reportable product means no send."""
    write_diagnostic(out_dir, diagnostic_record(today, code, message, gaps, started_at))
    return failure(code, message, status, gaps=gaps)


def write_artifacts(out_dir, artifacts):
    """Exclusive create of pre-rendered {name: text}; a partial write is rolled back."""
    created = []
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        for name, text in artifacts.items():
            path = out_dir / name
            with open(path, 'x', encoding='utf-8') as handle:
                created.append(path)
                handle.write(text)
    except FileExistsError:
        for path in created:
            path.unlink(missing_ok=True)
        raise
    return [out_dir / name for name in artifacts]


def gap_notice(out_dir, today, started_at, ready_at, clock, runner, receipt_dir, enabled,
               code, message, status, gaps):
    """Persist the local diagnostic before attempting the single daily gap notice."""
    record = diagnostic_record(today, code, message, gaps, started_at)
    path = write_diagnostic(out_dir, record)
    ready = ready_at or dt.datetime.now(datasource.SHANGHAI)
    if enabled and path is not None:
        kind = 'first_report' if render.before_deadline(started_at) and render.before_deadline(ready) else 'diagnostic'
        notice = {'target_date': today.isoformat(), 'report_kind': kind,
                  'degraded_cause': None if kind == 'first_report' else 'ready'}
        text = f'{today.isoformat()} 集合竞价终态数据不足，暂无法形成市场判断。\n缺口：{message}\n09:35 复核：核验终态数据和观察池。'
        outcome = deliver.deliver(notice, receipt_dir=receipt_dir, runner=runner, now=clock,
                                  gap_message=text)
        (out_dir / 'gap-delivery.json').write_text(json.dumps(outcome, ensure_ascii=False, indent=2),
                                                   encoding='utf-8')
    return failure(code, message, status, gaps=gaps)


def run(args, source=None, runner=None, receipt_dir=None, started_at=None, ready_at=None,
        delivery_clock=None):
    """`runner`/`receipt_dir` are delivery seams; `started_at`/`ready_at`/`delivery_clock` are clock seams."""
    started = time.monotonic()
    started_at = started_at or dt.datetime.now(datasource.SHANGHAI)
    if source is None:
        source = (datasource.FixtureSource(args.fixture) if args.fixture
                  else datasource.HithinkSource())
    request = {'command': 'market.auction-snapshot', 'stage': 'final', 'codes': [],
               'source': 'fixture' if args.fixture else 'hithink-finance'}

    today = source.today()
    out_dir = Path(args.out_dir) if args.out_dir else SKILL_DIR / 'user-data' / today.isoformat()
    handoff = premarket.load(today.isoformat())
    handoff_gaps = handoff.get('gaps', [])
    pre_benchmark = handoff.get('benchmark')
    pre_ladder = handoff.get('ladder')

    try:
        calendar = source.trading_calendar()
    except datasource.SourceError as exc:
        return failure('upstream-unavailable', str(exc), EXIT_UPSTREAM)
    if today.strftime('%Y%m%d') not in calendar:
        return failure('not-a-trading-day',
                       f'{today.isoformat()} 不是 A 股交易日（market calendar 未收录），未生成产物',
                       EXIT_NOT_TRADING_DAY)
    prior = prior_trading_day(calendar, today)
    # Reuse is only truthful while the handoff block still describes the prior day.
    if pre_benchmark is not None and stale(pre_benchmark, prior):
        handoff_gaps.append('盘前交接基准不可复用：日期与前一交易日不一致，保留缺口')
        pre_benchmark = None
    if pre_ladder is not None and stale(pre_ladder, prior):
        handoff_gaps.append('盘前交接梯队不可复用：日期与前一交易日不一致，保留缺口')
        pre_ladder = None

    try:
        codes = collect_codes(args)
    except ValueError as exc:
        return diagnose_and_fail(out_dir, today, started_at, 'universe-unavailable', str(exc),
                                 EXIT_UNIVERSE)
    assembled = None
    if not codes:
        assembled = handoff.get('watchlist')
        if assembled is None and args.fixture:
            # Historical fixture replays may provide their immutable watchlist directly.
            assembled = universe.from_watchlist(today.isoformat())
        if assembled is None:
            assembled = {'universe': [], 'gaps': ['盘前冻结观察池缺失'],
                         'source': {'kind': 'watchlist'}, 'grouping': {}}
        codes = [row['thscode'] for row in assembled['universe']]
    if not codes:
        detail = '；'.join(assembled['gaps']) if assembled else '缺少 --codes 或 --codes-file'
        return gap_notice(out_dir, today, started_at, ready_at, delivery_clock, runner, receipt_dir,
                          args.deliver, 'universe-unavailable', '盘前冻结观察池不可用', EXIT_UNIVERSE,
                          assembled['gaps'] if assembled else [detail])
    # 持仓腿必须先读：持仓代码要一并进入竞价请求，否则持仓联动只有空分布。
    note_inputs = None
    if assembled is not None:
        if args.fixture and not handoff.get('watchlist'):
            note_inputs = holdings.read(today.isoformat(), assembled, allow_subprocess=False)
        else:
            try:
                entries, evidence_data = holdings.from_watchlist(today.isoformat(), assembled)
                note_inputs = (entries, evidence_data, 'watchlist', [])
            except holdings.HoldingsError as exc:
                note_inputs = ([], {}, None, [f'持仓冻结信息缺口: {exc}'])

    # Single-batch deduplication and CAP truncation
    truncation_gaps = []
    deduped_codes = list(dict.fromkeys(codes))
    if len(deduped_codes) > universe.CAP:
        truncation_gaps.append(
            f'截断 {len(deduped_codes) - universe.CAP} 只（上限 {universe.CAP} 只）：'
            f'去重后 {len(deduped_codes)} 只，按输入优先序保留前 {universe.CAP} 只'
        )
        codes = deduped_codes[:universe.CAP]
    else:
        codes = deduped_codes
    request['codes'] = codes

    existing = [name for name in ('auction.json', 'auction.md') if (out_dir / name).exists()]
    if existing:
        return failure('artifact-exists',
                       f"{out_dir} 已存在 {'、'.join(existing)}，拒绝覆盖", EXIT_CONTRACT)

    startup_ms = stage_ms(started)
    try:
        snapshot = source.auction_final(codes)
        benchmark = pre_benchmark
        benchmark_gaps = [] if benchmark is not None else ['基准缺失：盘前交接未提供有效前一日基准']
        if args.fixture and benchmark is None:
            # Historical offline fixtures contain their own baseline; no live source is called.
            benchmark, benchmark_gaps = load_benchmark(source, prior)
            if pre_ladder is None:
                raw_ladder, ladder_errors = load_ladder(source)
                pre_ladder, fixture_ladder_gaps = prior_ladder(prior, raw_ladder, ladder_errors)
                benchmark_gaps.extend(fixture_ladder_gaps)
    except datasource.InputError as exc:
        return failure('universe-unavailable', str(exc), EXIT_UNIVERSE)
    except datasource.SourceError as exc:
        return gap_notice(out_dir, today, started_at, ready_at, delivery_clock, runner, receipt_dir,
                          args.deliver, 'upstream-unavailable', '终态竞价接口不可用', EXIT_UPSTREAM,
                          [str(exc)])

    ladder = pre_ladder
    ladder_gaps = [] if ladder is not None else ['连板梯队缺口：盘前未取得，关键路径等待阈值为 0 毫秒']

    if benchmark is not None and ladder is not None:
        # Extends the existing context block instead of inventing a parallel one.
        benchmark['ladder'] = ladder
        ladder_gaps = []
    elif benchmark is not None:
        benchmark['ladder'] = None
    elif ladder is not None:
        ladder_gaps = ['连板梯队对照未合并：前一日竞价基准不可用（见上条缺口）']
    benchmark_gaps = list(benchmark_gaps) + list(ladder_gaps)
    # Sampled after every context read: fetch_ms now measures the fetch, not the wait before it.
    fetched_at = stage_ms(started)

    try:
        render.gate_timing(snapshot, today)
    except render.ContractError as exc:
        return failure(exc.code, exc.message, EXIT_CONTRACT)
    if not snapshot['items']:
        missing_items = [f'{code} 未返回竞价数据' for code in codes]
        gaps = (list(handoff_gaps) + list(benchmark_gaps) + truncation_gaps + missing_items)
        return gap_notice(out_dir, today, started_at, ready_at, delivery_clock, runner, receipt_dir,
                          args.deliver, 'upstream-unavailable', '终态竞价未返回任何样本',
                          EXIT_UPSTREAM, gaps)

    # Only a watchlist-derived universe carries holdings linkage; --codes runs never
    # reach a private reader. --fixture is offline, so the subprocess reader is skipped.
    note = (holdings.analyze(today.isoformat(), snapshot['items'], assembled,
                             preloaded=note_inputs)
            if assembled is not None else {})

    elapsed_so_far = time.monotonic() - started
    remaining_budget = max(0.0, (BUDGET_MS / 1000.0) - elapsed_so_far)
    opt_evidence, opt_gaps = evidence.collect_optional_evidence(
        source, remaining_timeout=remaining_budget
    )

    result = build_result(today, snapshot, codes, request, assembled, note,
                          benchmark, benchmark_gaps, run_started_at=started_at)
    result['premarket_context'] = {'version': handoff.get('version'),
                                   'published_at': handoff.get('published_at'),
                                   'sources': handoff.get('sources', {})}
    if opt_evidence:
        result['optional_evidence'] = opt_evidence
    result['gaps'].extend(truncation_gaps)
    result['gaps'].extend(handoff_gaps)
    result['gaps'].extend(opt_gaps)
    # 指数只是参考：取不到就写缺口与 N/A，不影响核心产物与退出码。
    indices = metrics.indices_context(
        (opt_evidence or {}).get('indices') if isinstance(opt_evidence, dict) else None)
    result['indices'] = indices
    result['gaps'].extend(indices['gaps'])
    if assembled is not None:
        # 观察池按冻结用途分组；方向级条目已由 universe 记缺口，不在这里猜个股。
        result['watchlist_groups'] = metrics.watchlist_groups(result['universe'],
                                                              result['quotes'])
        result['direction_entries'] = assembled.get('direction_entries') or []
    result['delivery'] = deliver.disabled_record()
    rendered_at = stage_ms(started)
    result['timing'] = budget(started, {'startup_ms': startup_ms,
                                        'fetch_ms': fetched_at - startup_ms,
                                        'render_ms': rendered_at - fetched_at,
                                        'delivery_ms': None})
    # Readiness is a separate clock: a run that started in time but only became
    # readable after 09:30 is a diagnostic, and a diagnostic is never sent.
    render.stamp_ready(result, ready_at or dt.datetime.now(datasource.SHANGHAI))
    if result['timing']['budget_status'] == 'over':
        print(f"ℹ️ 引擎耗时 {result['timing']['elapsed_ms']}ms 超过 "
              f"{BUDGET_MS}ms 预算，已在产物 timing/gaps 中如实标注", file=sys.stderr)
        result['gaps'].append(
            f"时延超预算: 引擎数据阶段耗时 {result['timing']['elapsed_ms']}ms 超过 "
            f"{BUDGET_MS}ms 预算（如实记录，未重试，也不声称在窗口内完成）")

    # The validated initial artifacts are durable before the first send attempt.
    try:
        written = write_artifacts(out_dir, render.artifacts(result))
    except render.ContractError as exc:
        return failure(exc.code, exc.message, EXIT_CONTRACT)
    except FileExistsError:
        return failure('artifact-exists', f'{out_dir} 已被并发写入，拒绝覆盖', EXIT_CONTRACT)
    if args.deliver:
        result['delivery'] = deliver.deliver(result, receipt_dir=receipt_dir, runner=runner,
                                             now=delivery_clock)
        # Only a requested delivery has a duration; "not sent" stays null, never 0 ms.
        result['timing']['stages']['delivery_ms'] = stage_ms(started) - rendered_at
        if result['report_kind'] == 'diagnostic':
            print(f"ℹ️ 产物是诊断（degraded_cause={result['degraded_cause']}），"
                  f"不是 09:26 首报，不会发送", file=sys.stderr)
        # Replace each saved artifact atomically to append the delivery outcome.
        for name, content in render.artifacts(result).items():
            fd, temporary = tempfile.mkstemp(dir=out_dir, prefix='.auction-')
            try:
                with os.fdopen(fd, 'w', encoding='utf-8') as handle:
                    handle.write(content)
                os.replace(temporary, out_dir / name)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)

    if result['delivery']['status'] == 'failed':
        return failure('delivery-failed',
                       f"投递失败（{result['delivery']['reason']}）："
                       f"{result['delivery']['detail']}；产物已写入并标注 delivery，未重试",
                       EXIT_DELIVERY)

    if args.json:
        print(json.dumps({'ok': True, 'data': {'title': '集合竞价快照',
                                               'target_date': result['target_date'],
                                               'degraded': result['degraded'],
                                               'delivery': result['delivery']['status'],
                                               'timing': result['timing'],
                                               'artifacts': [str(path) for path in written],
                                               'quotes': len(result['quotes'])}},
                         ensure_ascii=False))
    else:
        print(f"✅ {result['target_date']} 竞价快照 {len(result['quotes'])} 只 "
              f"-> {written[0]}、{written[1]}")
    return EXIT_OK


def main(argv=None):
    parser = argparse.ArgumentParser(description='A 股集合竞价分析引擎')
    parser.add_argument('--today', action='store_true', required=True,
                        help='目标交易日 = Asia/Shanghai 今日，并用 market calendar 校验')
    parser.add_argument('--codes', action='append', help='逗号分隔的 thscode 清单')
    parser.add_argument('--codes-file', action='append', help='thscode 清单文件')
    parser.add_argument('--out-dir', help='产物目录，默认 user-data/<日期>/')
    parser.add_argument('--fixture', help='离线模式：读取录制的响应目录')
    parser.add_argument('--json', action='store_true', help='同时向 stdout 输出结果信封')
    parser.add_argument('--deliver', action='store_true',
                        help='推送到投资飞书群（默认不推送；同日同产物同幂等键只发一次，'
                             '失败不自动重试，退出码 6）')
    return run(parser.parse_args(argv))


if __name__ == '__main__':
    sys.exit(main())
