"""The only module that talks to hithink-finance. One protocol, two sources."""
import datetime as dt
import json
import subprocess
from pathlib import Path

SHANGHAI = dt.timezone(dt.timedelta(hours=8))
CLI = 'hithink-finance'

# Auction-stage fields the engine may see. Anything else in the upstream item,
# notably last_price/open_price from the continuous session, is dropped here.
AUCTION_FIELDS = (
    'thscode', 'ticker', 'name', 'auction_price', 'auction_pct', 'auction_volume',
    'auction_amount', 'auction_unmatched', 'auction_turnover_pct',
    'auction_yesterday_ratio_pct', 'auction_volume_ratio', 'pre_close_price',
    'float_market_cap',
)


class SourceError(Exception):
    """Upstream data could not be fetched or is not usable."""


class InputError(SourceError):
    """The upstream rejected our arguments (bad thscode, unsupported stage)."""


def sanitize_item(item):
    return {field: item[field] for field in AUCTION_FIELDS if field in item}


def sanitize_snapshot(envelope):
    data = envelope.get('data') or {}
    return {
        'timestamp': data.get('timestamp'),
        'auction_phase': data.get('auction_phase'),
        'data_status': data.get('data_status'),
        'items': [sanitize_item(item) for item in data.get('item') or []],
    }


class HithinkSource:
    """Shells out to the hithink-finance CLI."""

    def __init__(self, binary=CLI):
        self.binary = binary

    def _call(self, args):
        result = subprocess.run([self.binary, *args], text=True, capture_output=True)
        # Failures are written to stderr, successes to stdout.
        for stream in (result.stdout, result.stderr):
            try:
                envelope = json.loads(stream)
            except json.JSONDecodeError:
                continue
            error = envelope.get('error') or {}
            if not envelope.get('ok') and error.get('category') == 'validation':
                raise InputError(f"hithink-finance {args[0]}: "
                                 f"{error.get('code')}: {error.get('message')}")
            if not envelope.get('ok'):
                raise SourceError(f"hithink-finance {args[0]}: "
                                  f"{error.get('code')}: {error.get('message')}")
            return envelope
        detail = (result.stderr or result.stdout or '').strip().splitlines()
        raise SourceError(f'hithink-finance {args[0]}: unreadable response: '
                          f'{detail[-1] if detail else "empty output"}')

    def today(self):
        return dt.datetime.now(SHANGHAI).date()

    def trading_calendar(self):
        envelope = self._call(['market', 'calendar', '--format', 'json'])
        return {item['date'] for item in (envelope.get('data') or {}).get('item') or []}

    def auction_final(self, codes):
        envelope = self._call(['market', 'auction-snapshot', '--thscodes', ','.join(codes),
                               '--stage', 'final', '--format', 'json'])
        return sanitize_snapshot(envelope)

    def auction_benchmark(self, date=None):
        args = ['market', 'auction-benchmark', '--format', 'json']
        if date:
            args.extend(['--date', date])
        return self._call(args).get('data') or {}


class FixtureSource:
    """Replays recorded responses; never touches the network."""

    def __init__(self, directory):
        self.directory = Path(directory)

    def _load(self, name):
        path = self.directory / name
        try:
            return json.loads(path.read_text(encoding='utf-8'))
        except (OSError, json.JSONDecodeError) as exc:
            raise SourceError(f'fixture {path}: {exc}') from exc

    def today(self):
        # A recorded run is replayed as the day it was recorded.
        snapshot = sanitize_snapshot(self._load('auction-snapshot.json'))
        return dt.datetime.fromtimestamp(snapshot['timestamp'] / 1000, SHANGHAI).date()

    def trading_calendar(self):
        envelope = self._load('calendar.json')
        return {item['date'] for item in (envelope.get('data') or {}).get('item') or []}

    def auction_final(self, codes):
        snapshot = sanitize_snapshot(self._load('auction-snapshot.json'))
        # Replay only what was asked for, like the upstream does.
        snapshot['items'] = [item for item in snapshot['items']
                             if item.get('thscode') in codes]
        return snapshot

    def auction_benchmark(self, date=None):
        return self._load('auction-benchmark.json').get('data') or {}
