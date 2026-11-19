#!/usr/bin/env python3
"""Prepare and reuse a private, bounded premarket handoff."""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

import datasource
import metrics

KINDS = ('review', 'briefing', 'watchlist')
ZONE = ZoneInfo('Asia/Shanghai')


def digest(value):
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return 'sha256:' + hashlib.sha256(data.encode()).hexdigest()


def timestamp(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError('时间必须带时区')
    return parsed


def cache_path(day, cache_dir=None):
    dt.date.fromisoformat(day)
    base = Path(cache_dir) if cache_dir else Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'a-share-auction-analysis' / 'premarket'
    if 'user-data' in base.resolve().parts:
        raise ValueError('交接缓存不得写入 user-data')
    return base / (day + '.json')


def prior_trading_day(calendar, day):
    """Latest calendar day strictly before `day` -> date, or None (same rule as the engine)."""
    earlier = [entry for entry in calendar
               if isinstance(entry, str) and len(entry) == 8 and entry.isdigit()
               and entry < day.strftime('%Y%m%d')]
    if not earlier:
        return None
    latest = max(earlier)
    return dt.date(int(latest[:4]), int(latest[4:6]), int(latest[6:]))


def prefetch(source, day):
    """Prior-day benchmark and ladder for this handoff; failures are gaps, never invented."""
    try:
        calendar = source.trading_calendar()
    except datasource.SourceError as exc:
        return None, None, [f'盘前预取缺口: 交易日历不可用: {exc}']
    prior = prior_trading_day(calendar, day)
    if prior is None:
        return None, None, ['盘前预取缺口: market calendar 无早于目标日的交易日']
    gaps = []
    benchmark = ladder = None
    try:
        benchmark, benchmark_gaps = metrics.benchmark_context(
            source.auction_benchmark(prior.isoformat()), prior.isoformat())
        if not benchmark['item_count']:
            benchmark_gaps.append(f'竞价基准缺口: {prior.isoformat()} 返回 0 条，未编造基准')
        gaps.extend(benchmark_gaps)
    except datasource.SourceError as exc:
        gaps.append(f'竞价基准缺口: {exc}（未编造前一日基准）')
    try:
        ladder, ladder_gaps = metrics.ladder_baseline(
            source.limit_up_ladder(), prior.isoformat())
        gaps.extend(ladder_gaps)
    except datasource.SourceError as exc:
        gaps.append(f'连板梯队缺口: {exc}（未编造连板高度）')
    return benchmark, ladder, gaps


def prepare(day, sources, root, cache_dir=None, now=None, source=None):
    dt.date.fromisoformat(day)
    now = timestamp(now) if now else dt.datetime.now(ZONE)
    root = Path(root).resolve()
    result = {'schema_version': 1, 'target_date': day, 'prepared_at': now.isoformat(),
              'sources': {}, 'gaps': []}
    if now.astimezone(ZONE) >= dt.datetime.combine(dt.date.fromisoformat(day), dt.time(9, 25), ZONE):
        result['gaps'].append('盘前准备晚于或等于目标日 09:25')
    for kind in KINDS:
        item = sources.get(kind)
        if not isinstance(item, dict):
            result['gaps'].append(f'{kind} 来源缺失')
            continue
        if item.get('target_date') != day:
            result['gaps'].append(f'{kind} 来源过期或目标日不匹配')
            continue
        try:
            observed = timestamp(item['observed_at'])
            published = timestamp(item['published_at'])
            if observed > now or published > now:
                raise ValueError('来源时点或发布时间晚于准备时间')
            ref = item['ref']
            if not isinstance(ref, str) or not ref or Path(ref).is_absolute():
                raise ValueError('来源引用必须是研究根目录下的相对路径')
            path = (root / ref).resolve()
            if not path.is_relative_to(root):
                raise ValueError('来源引用超出研究根目录')
            topics = item.get('topics', [])
            if not isinstance(topics, list) or len(topics) > 50 or any(
                not isinstance(x, str) or not re.fullmatch(r'[\u4e00-\u9fffA-Za-z·]{1,30}', x)
                or re.search(r'账户|账号|数量|成本|市值|盈亏|持仓|资金|券商|负债|盈利|亏损|account|quantity|cost|market|pnl|profit', x, re.I)
                for x in topics
            ):
                raise ValueError('隐私或主题格式不合规')
            codes = item.get('codes', [])
            if not isinstance(codes, list) or len(codes) > 200 or any(
                not isinstance(code, str) or not re.fullmatch(r'[0-9]{6}(?:\.(?:SH|SZ|BJ))?', code)
                for code in codes
            ):
                raise ValueError('证券代码格式不合规')
            data = path.read_bytes()
            result['sources'][kind] = {'ref': ref, 'sha256': hashlib.sha256(data).hexdigest(),
                                       'observed_at': observed.isoformat(),
                                       'published_at': published.isoformat(), 'topics': topics,
                                       'codes': codes}
        except (OSError, ValueError, TypeError, KeyError) as exc:
            result['gaps'].append(f'{kind} 来源缺失或无效: {exc}')
    if source is not None:
        # #143: the prior-day benchmark and ladder belong to premarket, not the 09:26 run.
        benchmark, ladder, prefetch_gaps = prefetch(source, dt.date.fromisoformat(day))
        if benchmark is not None:
            result['benchmark'] = benchmark
        if ladder is not None:
            result['ladder'] = ladder
        result['gaps'].extend(prefetch_gaps)
    result['version'] = digest(result)
    path = cache_path(day, cache_dir)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.premarket-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return result


def load(day, cache_dir=None):
    try:
        path = cache_path(day, cache_dir)
        result = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(result, dict):
            raise ValueError('交接内容不是对象')
        version = result.get('version')
        content = {k: v for k, v in result.items() if k != 'version'}
        if result.get('schema_version') != 1 or version != digest(content):
            return {'sources': {}, 'gaps': ['盘前交接版本冲突或内容校验失败']}
        if result.get('target_date') != day:
            return {'sources': {}, 'gaps': ['盘前交接过期：目标日不匹配']}
        return result
    except FileNotFoundError:
        return {'sources': {}, 'gaps': ['盘前交接缺失：请先执行盘前准备']}
    except (OSError, ValueError, TypeError) as exc:
        return {'sources': {}, 'gaps': [f'盘前交接不可用: {exc}']}


def main():
    parser = argparse.ArgumentParser(description='盘前交接准备与读取')
    parser.add_argument('action', choices=('prepare', 'read'))
    parser.add_argument('--date', required=True, help='目标日 YYYY-MM-DD')
    parser.add_argument('--manifest', help='人工整理的来源清单 JSON')
    parser.add_argument('--research-root', default=os.environ.get('INVESTRAG_ROOT'))
    parser.add_argument('--cache-dir', help='私有缓存目录，默认 XDG_CACHE_HOME')
    parser.add_argument('--prefetch', action='store_true',
                        help='盘前预取前一日竞价基准与连板梯队（hithink-finance）')
    parser.add_argument('--fixture', help='离线预取：读取录制的响应目录')
    args = parser.parse_args()
    try:
        source = (datasource.FixtureSource(args.fixture) if args.fixture
                  else datasource.HithinkSource() if args.prefetch else None)
        if args.action == 'read':
            result = load(args.date, args.cache_dir)
        else:
            if not args.research_root:
                raise ValueError('请通过 --research-root 或 INVESTRAG_ROOT 指定研究根目录')
            if not args.manifest:
                raise ValueError('请通过 --manifest 指定来源清单')
            sources = json.loads(Path(args.manifest).read_text(encoding='utf-8'))
            if not isinstance(sources, dict):
                raise ValueError('来源清单必须是 JSON 对象')
            result = prepare(args.date, sources, args.research_root, args.cache_dir,
                             source=source)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, TypeError) as exc:
        print(f'盘前交接失败: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
