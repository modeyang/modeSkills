#!/usr/bin/env python3
"""A-share auction engine: trading-day gate -> final auction snapshot -> artifacts."""
import argparse
import concurrent.futures
import datetime as dt
import json
import sys
from pathlib import Path

import datasource
import deliver
import holdings
import metrics
import render
import universe

# T5 owns the contract version and both artifact texts. `render_markdown` stays an
# engine-level name because T6 and the T3 privacy tests read the message text here.
SCHEMA_VERSION = render.SCHEMA_VERSION
render_markdown = render.render_markdown
SKILL_DIR = Path(__file__).resolve().parents[1]

EXIT_OK = 0
EXIT_NOT_TRADING_DAY = 2
EXIT_UNIVERSE = 3
EXIT_UPSTREAM = 4
EXIT_CONTRACT = 5
EXIT_DELIVERY = 6


def failure(code, message, status):
    print(json.dumps({'ok': False, 'code': code, 'message': message}, ensure_ascii=False))
    return status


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


def load_benchmark(source, calendar, today):
    """Prior-day auction benchmark as context; failure is a gap, never an invented baseline."""
    prior = prior_trading_day(calendar, today)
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


def fetch_snapshot_and_benchmark(source, codes, calendar, today):
    """Two independent reads; run them together to stay inside the 1.5s CLI budget."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        snapshot = pool.submit(source.auction_final, codes)
        benchmark = pool.submit(load_benchmark, source, calendar, today)
        return snapshot.result(), benchmark.result()


def build_result(today, snapshot, codes, request, assembled=None, holdings_note=None,
                 benchmark=None, benchmark_gaps=()):
    as_of = render.as_of_from_snapshot(snapshot)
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
    # A fallback that answered is not a report-level gap; reader failures stay in the note.
    holdings_gaps = [] if notes.get('source') else (notes.get('gaps') or [])
    return {
        'schema_version': SCHEMA_VERSION,
        'target_date': today.isoformat(),
        'as_of': as_of.isoformat(),
        'stage': 'final',
        'data_status': snapshot['data_status'],
        'degraded': render.is_degraded(as_of),
        'request': request,
        'universe': entries,
        'universe_source': source,
        'quotes': quotes,
        'sector_groups': sector_groups,
        'sentiment': metrics.sentiment(quotes),
        'benchmark': benchmark,
        'recheck_anchors': metrics.recheck_anchors(quotes, risk_codes),
        'holdings_note': notes,
        'gaps': gaps + sector_gaps + list(benchmark_gaps) + holdings_gaps,
    }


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


def run(args, source=None, runner=None, receipt_dir=None):
    """`runner`/`receipt_dir` are the delivery seams: tests inject a fake lark-cli."""
    if source is None:
        source = (datasource.FixtureSource(args.fixture) if args.fixture
                  else datasource.HithinkSource())
    request = {'command': 'market.auction-snapshot', 'stage': 'final', 'codes': [],
               'source': 'fixture' if args.fixture else 'hithink-finance'}

    today = source.today()
    try:
        calendar = source.trading_calendar()
    except datasource.SourceError as exc:
        return failure('upstream-unavailable', str(exc), EXIT_UPSTREAM)
    if today.strftime('%Y%m%d') not in calendar:
        return failure('not-a-trading-day',
                       f'{today.isoformat()} 不是 A 股交易日（market calendar 未收录），未生成产物',
                       EXIT_NOT_TRADING_DAY)

    try:
        codes = collect_codes(args)
    except ValueError as exc:
        return failure('universe-unavailable', str(exc), EXIT_UNIVERSE)
    assembled = None
    if not codes:
        assembled = universe.from_watchlist(today.isoformat())
        codes = [row['thscode'] for row in assembled['universe']]
    if not codes:
        detail = '；'.join(assembled['gaps']) if assembled else '缺少 --codes 或 --codes-file'
        return failure('universe-unavailable', f'未提供 --codes，且观察池不可用：{detail}',
                       EXIT_UNIVERSE)
    request['codes'] = codes

    out_dir = Path(args.out_dir) if args.out_dir else SKILL_DIR / 'user-data' / today.isoformat()
    existing = [name for name in ('auction.json', 'auction.md') if (out_dir / name).exists()]
    if existing:
        return failure('artifact-exists',
                       f"{out_dir} 已存在 {'、'.join(existing)}，拒绝覆盖", EXIT_CONTRACT)

    try:
        snapshot, (benchmark, benchmark_gaps) = fetch_snapshot_and_benchmark(
            source, codes, calendar, today)
    except datasource.InputError as exc:
        return failure('universe-unavailable', str(exc), EXIT_UNIVERSE)
    except datasource.SourceError as exc:
        return failure('upstream-unavailable', str(exc), EXIT_UPSTREAM)

    try:
        as_of = render.gate_timing(snapshot, today)
    except render.ContractError as exc:
        return failure(exc.code, exc.message, EXIT_CONTRACT)
    if not snapshot['items']:
        return failure(
            'upstream-unavailable',
            f"竞价快照不可用：data_status={snapshot['data_status']}, "
            f"items=0, as_of={as_of.isoformat()}", EXIT_UPSTREAM)

    # Only a watchlist-derived universe carries holdings linkage; --codes runs never
    # reach a private reader. --fixture is offline, so the subprocess reader is skipped.
    note = (holdings.analyze(today.isoformat(), snapshot['items'], assembled,
                             allow_subprocess=not args.fixture)
            if assembled is not None else {})
    result = build_result(today, snapshot, codes, request, assembled, note,
                          benchmark, benchmark_gaps)
    do_deliver = bool(getattr(args, 'deliver', False)) and not args.no_deliver
    # Delivery runs before the artifacts are written so the outcome is recorded in them.
    result['delivery'] = (deliver.deliver(result, receipt_dir=receipt_dir, runner=runner)
                          if do_deliver else deliver.disabled_record())
    # Gates run before the output directory exists: a violating run writes nothing.
    try:
        texts = render.artifacts(result)
        written = write_artifacts(out_dir, texts)
    except render.ContractError as exc:
        return failure(exc.code, exc.message, EXIT_CONTRACT)
    except FileExistsError:
        return failure('artifact-exists', f'{out_dir} 已被并发写入，拒绝覆盖', EXIT_CONTRACT)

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
                                               'artifacts': [str(path) for path in written],
                                               'quotes': len(result['quotes'])}},
                         ensure_ascii=False))
    else:
        print(f"{result['target_date']} 竞价快照 {len(result['quotes'])} 只 "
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
    parser.add_argument('--no-deliver', action='store_true',
                        help='跳过推送（默认行为，保留兼容；与 --deliver 同时出现时以跳过为准）')
    return run(parser.parse_args(argv))


if __name__ == '__main__':
    sys.exit(main())
