"""Stateless redacted Portfolio X-Ray & Substitution Risk Radar over loaded ontologies."""
from dataclasses import dataclass
import json
import math
from pathlib import Path
import sys

from .companies import PUBLIC_MARKETS, normalize_ticker
from .graph import contains_host_path
from .securities import CompanyEntity, SecurityIndex

XRAY_NOTICE = (
    '本输出仅反映静态产业链本体结构暴露与替代风险，不包含实时行情、估值或收益预测，不构成投资建议；'
    '所有输入均在内存中完成脱敏白名单投影，不写入磁盘且不保留账户或绝对金额信息。'
)
WEIGHT_SUM_EPS = 1e-6


class XRayInputError(ValueError):
    """Raised when portfolio input JSON is malformed or violates weight/schema contracts."""


@dataclass(frozen=True)
class SanitizedPosition:
    """Strictly whitelisted in-memory holding record (never stores account/price/cost/quantity/value)."""

    raw_ticker: str
    market_hint: str | None
    weight: float


@dataclass(frozen=True)
class ExposureHit:
    """Flattened, sanitized business exposure hit for a mapped portfolio holding."""

    entity_key: str
    ticker: str
    company_id: str
    name: str
    market: str | None
    weight: float
    ontology_id: str
    ontology_title: str
    adapter: str
    node_id: str
    node_name: str
    node_kind: str
    segment_id: str
    segment_label: str
    stage: str | None
    role: str
    business_id: str
    verification_status: str
    commercial: str | None
    legacy: bool
    revenue_exposure_pct: int | float | list | None
    supply_tier: str | None
    global_alignment: str | None
    customer_anchors: tuple[str, ...]
    facets: tuple[tuple[str, str], ...]


def _round_weight(value: float) -> float:
    return round(float(value), 6)


def _parse_finite_number(raw, field_label: str) -> float:
    if isinstance(raw, bool):
        raise XRayInputError(f'{field_label} must be a finite number')
    if isinstance(raw, (int, float)):
        num = float(raw)
    elif isinstance(raw, str) and raw.strip():
        try:
            num = float(raw.strip())
        except ValueError as exc:
            raise XRayInputError(f'{field_label} must be a finite number') from exc
    else:
        raise XRayInputError(f'{field_label} must be a finite number')
    if not math.isfinite(num):
        raise XRayInputError(f'{field_label} must be a finite number')
    return num


def _parse_market_hint(raw, idx: int) -> str | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise XRayInputError(f'positions[{idx}].market must be a supported market code')
    if isinstance(raw, int):
        # Numeric broker market codes (e.g. 0, 1, 2 from portfolio-sync) are ignored safely.
        return None
    if not isinstance(raw, str):
        raise XRayInputError(f'positions[{idx}].market must be a supported market code')
    cleaned = raw.strip()
    if not cleaned or cleaned.isdigit():
        return None
    upper = cleaned.upper()
    if upper in PUBLIC_MARKETS:
        return upper
    raise XRayInputError(f'positions[{idx}].market must be one of {" / ".join(PUBLIC_MARKETS)}')


def _extract_raw_entries(payload) -> list[dict]:
    if isinstance(payload, list):
        entries = payload
    elif isinstance(payload, dict):
        if 'positions' in payload:
            entries = payload['positions']
        elif 'holdings' in payload:
            entries = payload['holdings']
        else:
            raise XRayInputError('input JSON object must contain a "positions" or "holdings" list')
    else:
        raise XRayInputError('input JSON must be a list or an object containing "positions"/"holdings"')
    if not isinstance(entries, list) or not entries:
        raise XRayInputError('input contains no positions')
    return entries


def parse_redacted_portfolio(raw_text: str) -> tuple[list[SanitizedPosition], str, list[str]]:
    """Parse portfolio JSON and immediately project to whitelisted sanitized positions.

    Never echoes raw JSON fragments, account identifiers, names, quantities, prices, costs,
    or absolute market values into return values or exception messages.
    """
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise XRayInputError('invalid JSON input') from exc

    raw_entries = _extract_raw_entries(payload)
    extracted: list[tuple[str, str | None, float | None, float | None]] = []
    has_weight = []
    has_value = []

    for idx, item in enumerate(raw_entries):
        if not isinstance(item, dict):
            raise XRayInputError(f'positions[{idx}] must be a JSON object')
        raw_ticker = None
        for key in ('ticker', 'code', 'symbol'):
            candidate = item.get(key)
            if isinstance(candidate, str) and candidate.strip():
                raw_ticker = candidate.strip()
                break
        if raw_ticker is None:
            raise XRayInputError(f'positions[{idx}] is missing a non-empty ticker/code')

        market_hint = _parse_market_hint(item.get('market'), idx)

        weight_val = None
        if 'weight' in item and item['weight'] is not None:
            weight_val = _parse_finite_number(item['weight'], f'positions[{idx}].weight')
            if weight_val < 0.0 or weight_val > 1.0:
                raise XRayInputError(f'positions[{idx}].weight must be within [0, 1]')

        mv_val = None
        for mv_key in ('market_value', 'value'):
            if mv_key in item and item[mv_key] is not None:
                mv_val = _parse_finite_number(item[mv_key], f'positions[{idx}].{mv_key}')
                if mv_val < 0.0:
                    raise XRayInputError(f'positions[{idx}].{mv_key} must be non-negative')
                break

        has_weight.append(weight_val is not None)
        has_value.append(mv_val is not None)
        extracted.append((raw_ticker, market_hint, weight_val, mv_val))

    warnings: list[str] = []
    if any(has_weight):
        if not all(has_weight):
            raise XRayInputError('mixed explicit weight and missing weight entries are not allowed')
        total_weight = sum(w for _, _, w, _ in extracted if w is not None)
        if total_weight > 1.0 + WEIGHT_SUM_EPS:
            raise XRayInputError('sum of explicit weights exceeds 1.0; weights must be 0-1 proportions')
        positions = [
            SanitizedPosition(raw_ticker=t, market_hint=m, weight=float(w))
            for t, m, w, _ in extracted
            if w is not None
        ]
        return positions, 'explicit_weights', warnings

    if any(has_value):
        if not all(has_value):
            raise XRayInputError('mixed market value and missing market value entries are not allowed')
        total_mv = sum(v for _, _, _, v in extracted if v is not None)
        if total_mv <= 0.0:
            raise XRayInputError('sum of market values must be positive to normalize weights')
        positions = [
            SanitizedPosition(raw_ticker=t, market_hint=m, weight=float(v) / total_mv)
            for t, m, _, v in extracted
            if v is not None
        ]
        warnings.append('输入未提供显式权重，已仅按股票持仓市值在内存中归一化为相对权重（不含现金与衍生品），绝对金额已立即丢弃。')
        return positions, 'equity_only_normalized', warnings

    equal_w = 1.0 / len(extracted)
    positions = [
        SanitizedPosition(raw_ticker=t, market_hint=m, weight=equal_w)
        for t, m, _, _ in extracted
    ]
    warnings.append('输入未提供权重或市值，已回退为等权假设（equal_weight_fallback），请补充权重以获得真实仓位集中度。')
    return positions, 'equal_weight_fallback', warnings


def read_portfolio_input(input_arg: str) -> str:
    """Read raw portfolio JSON text from stdin ('-') or a local file path (read-only)."""
    if input_arg == '-':
        return sys.stdin.read()
    path = Path(input_arg)
    if not path.is_file():
        raise XRayInputError(f'input file not found: {path.name}')
    try:
        return path.read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        raise XRayInputError(f'unable to read input file: {path.name}') from exc


def _serialize_candidate(entity: CompanyEntity) -> dict:
    return {
        'company_id': entity.company_id,
        'name': entity.name,
        'ticker': entity.ticker,
        'market': entity.market,
        'listings': entity.listings,
        'ontologies': [onto.ontology_id for onto, _ in entity.records],
    }


def _exposure_revenue_weighted(weight: float, rev_pct) -> float | list[float] | None:
    if rev_pct is None:
        return None
    if isinstance(rev_pct, list) and len(rev_pct) == 2:
        return [_round_weight(weight * (float(rev_pct[0]) / 100.0)), _round_weight(weight * (float(rev_pct[1]) / 100.0))]
    if isinstance(rev_pct, (int, float)) and not isinstance(rev_pct, bool):
        return _round_weight(weight * (float(rev_pct) / 100.0))
    return None


def _position_revenue_weighted(weight: float, hits: list[ExposureHit]) -> tuple[float | list[float] | None, float | None, float | None, bool]:
    """Compute per-holding revenue_weighted_exposure across hits in a single node.

    Returns (serialized_value, low, high, is_range). Absence stays None (unknown, never 0).
    """
    if not hits:
        return None, None, None, False
    low_pct = 0.0
    high_pct = 0.0
    has_range = False
    for hit in hits:
        if hit.legacy or hit.revenue_exposure_pct is None:
            return None, None, None, False
        rev = hit.revenue_exposure_pct
        if isinstance(rev, list) and len(rev) == 2:
            low_pct += float(rev[0])
            high_pct += float(rev[1])
            has_range = True
        elif isinstance(rev, (int, float)) and not isinstance(rev, bool):
            low_pct += float(rev)
            high_pct += float(rev)
        else:
            return None, None, None, False
    capped_low = min(100.0, low_pct)
    capped_high = min(100.0, high_pct)
    r_low = weight * (capped_low / 100.0)
    r_high = weight * (capped_high / 100.0)
    if has_range:
        return [_round_weight(r_low), _round_weight(r_high)], r_low, r_high, True
    return _round_weight(r_low), r_low, r_high, False


def _serialize_exposure_detail(hit: ExposureHit) -> dict:
    rev_pct = None if hit.legacy else hit.revenue_exposure_pct
    return {
        'business_id': hit.business_id,
        'role': hit.role,
        'verification_status': hit.verification_status,
        'commercial': hit.commercial,
        'legacy': hit.legacy,
        'revenue_exposure_pct': rev_pct,
        'revenue_weighted_exposure': _exposure_revenue_weighted(hit.weight, rev_pct),
        'supply_tier': hit.supply_tier,
        'global_alignment': hit.global_alignment,
        'customer_anchors': list(hit.customer_anchors),
        'facets': [fid for fid, _ in hit.facets],
    }


def _collect_exposure_hits(mapped_list: list[dict]) -> list[ExposureHit]:
    hits: list[ExposureHit] = []
    for entry in mapped_list:
        entity: CompanyEntity = entry['entity']
        ticker = entry['ticker']
        weight = entry['weight']
        for onto, company in entity.records:
            config = onto.data['config']
            nodes_by_id = {n['id']: n for n in config.get('nodes', [])}
            segments_by_id = {s['id']: s.get('label', s['id']) for s in config.get('segments', [])}
            facets_by_id = {f['id']: f.get('label', f['id']) for f in config.get('facets', [])}
            for exp in company.get('exposures') or []:
                node_id = exp['node']
                node = nodes_by_id.get(node_id, {})
                seg_id = node.get('segment', '')
                is_legacy = bool(exp.get('legacy') or company.get('legacy_only'))
                verification_status = 'unverified' if is_legacy else exp.get('verification_status', 'unverified')
                exp_facets = tuple(
                    (fid, facets_by_id.get(fid, fid))
                    for fid in (exp.get('facets') or [])
                )
                hits.append(
                    ExposureHit(
                        entity_key=entity.entity_key,
                        ticker=ticker,
                        company_id=entity.company_id,
                        name=entity.name,
                        market=entity.market,
                        weight=weight,
                        ontology_id=onto.ontology_id,
                        ontology_title=onto.title,
                        adapter=onto.adapter,
                        node_id=node_id,
                        node_name=node.get('name', node_id),
                        node_kind=node.get('node_kind', 'supply'),
                        segment_id=seg_id,
                        segment_label=segments_by_id.get(seg_id, seg_id),
                        stage=node.get('stage'),
                        role=exp['role'],
                        business_id=exp['business_id'],
                        verification_status=verification_status,
                        commercial=exp.get('commercial'),
                        legacy=is_legacy,
                        revenue_exposure_pct=None if is_legacy else exp.get('revenue_exposure_pct'),
                        supply_tier=exp.get('supply_tier'),
                        global_alignment=exp.get('global_alignment'),
                        customer_anchors=tuple(exp.get('customer_anchors') or ()),
                        facets=exp_facets,
                    )
                )
    return hits


def _group_hits_by_entity(hits: list[ExposureHit]) -> list[tuple[ExposureHit, list[ExposureHit]]]:
    grouped: dict[str, list[ExposureHit]] = {}
    for hit in hits:
        grouped.setdefault(hit.entity_key, []).append(hit)
    ordered = sorted(
        ((group[0], group) for group in grouped.values()),
        key=lambda pair: (-pair[0].weight, pair[0].company_id, pair[0].ticker),
    )
    return ordered


def _build_simple_position_summary(rep: ExposureHit, group: list[ExposureHit], include_exposures: bool) -> dict:
    item = {
        'ticker': rep.ticker,
        'company_id': rep.company_id,
        'name': rep.name,
        'market': rep.market,
        'weight': _round_weight(rep.weight),
        'nodes': sorted({h.node_id for h in group}),
    }
    if include_exposures:
        item['exposures'] = [_serialize_exposure_detail(h) for h in sorted(group, key=lambda h: (h.ontology_id, h.node_id, h.business_id))]
    return item


def _build_dimension_items(
    hits: list[ExposureHit],
    key_extractor,
    meta_builder,
    include_exposures: bool,
) -> list[dict]:
    buckets: dict = {}
    metas: dict = {}
    for hit in hits:
        for key, meta in key_extractor(hit):
            buckets.setdefault(key, []).append(hit)
            if key not in metas:
                metas[key] = meta

    items = []
    for key, bucket_hits in buckets.items():
        grouped = _group_hits_by_entity(bucket_hits)
        blast_radius = _round_weight(sum(rep.weight for rep, _ in grouped))
        entry = meta_builder(key, metas[key], bucket_hits)
        entry.update({
            'max_blast_radius': blast_radius,
            'position_count': len(grouped),
            'positions': [
                _build_simple_position_summary(rep, grp, include_exposures=include_exposures)
                for rep, grp in grouped
            ],
        })
        items.append((key, entry))

    items.sort(key=lambda pair: (-pair[1]['max_blast_radius'], pair[0]))
    return [entry for _, entry in items]


def _build_node_items(hits: list[ExposureHit], include_exposures: bool) -> list[dict]:
    buckets: dict[tuple[str, str], list[ExposureHit]] = {}
    for hit in hits:
        buckets.setdefault((hit.ontology_id, hit.node_id), []).append(hit)

    items = []
    for key, bucket_hits in buckets.items():
        sample = bucket_hits[0]
        grouped = _group_hits_by_entity(bucket_hits)
        blast_radius = _round_weight(sum(rep.weight for rep, _ in grouped))

        positions_out = []
        all_complete = bool(grouped)
        total_low = 0.0
        total_high = 0.0
        any_range = False
        for rep, grp in grouped:
            pos_rwe, p_low, p_high, p_range = _position_revenue_weighted(rep.weight, grp)
            if p_low is None or p_high is None:
                all_complete = False
            else:
                total_low += p_low
                total_high += p_high
                any_range = any_range or p_range
            pos_dict = {
                'ticker': rep.ticker,
                'company_id': rep.company_id,
                'name': rep.name,
                'market': rep.market,
                'weight': _round_weight(rep.weight),
                'revenue_weighted_exposure': pos_rwe,
            }
            if include_exposures:
                pos_dict['exposures'] = [
                    _serialize_exposure_detail(h)
                    for h in sorted(grp, key=lambda h: h.business_id)
                ]
            positions_out.append(pos_dict)

        if all_complete:
            node_rwe = (
                [_round_weight(total_low), _round_weight(total_high)]
                if any_range
                else _round_weight(total_low)
            )
        else:
            node_rwe = None

        entry = {
            'ontology_id': sample.ontology_id,
            'node_id': sample.node_id,
            'node_name': sample.node_name,
            'node_kind': sample.node_kind,
            'segment': sample.segment_id,
            'stage': sample.stage,
            'max_blast_radius': blast_radius,
            'revenue_weighted_exposure': node_rwe,
            'revenue_exposure_complete': all_complete,
            'position_count': len(grouped),
            'positions': positions_out,
        }
        items.append((key, entry))

    items.sort(key=lambda pair: (-pair[1]['max_blast_radius'], pair[0]))
    return [entry for _, entry in items]



def _build_substitution_risk_items(ontologies, node_items: list[dict]) -> list[dict]:
    nodes_hit = {(item['ontology_id'], item['node_id']): item for item in node_items}
    results = []
    for onto in ontologies:
        nodes_by_id = {n['id']: n for n in onto.data['config'].get('nodes', [])}
        for edge in onto.data.get('edges') or []:
            if edge.get('relation') != 'substitute_for':
                continue
            target_id = edge['to']
            source_id = edge['from']
            node_entry = nodes_hit.get((onto.ontology_id, target_id))
            if node_entry is None:
                continue
            tipping = edge.get('tipping_point')
            results.append({
                'ontology_id': onto.ontology_id,
                'source_node': source_id,
                'source_node_name': nodes_by_id.get(source_id, {}).get('name', source_id),
                'target_node': target_id,
                'target_node_name': nodes_by_id.get(target_id, {}).get('name', target_id),
                'relation': 'substitute_for',
                'confidence': edge.get('confidence'),
                'tipping_point': tipping,
                'tipping_point_missing': tipping is None,
                'max_blast_radius': node_entry['max_blast_radius'],
                'revenue_weighted_exposure': node_entry['revenue_weighted_exposure'],
                'revenue_exposure_complete': node_entry['revenue_exposure_complete'],
                'position_count': node_entry['position_count'],
                'positions': node_entry['positions'],
            })
    results.sort(key=lambda r: (-r['max_blast_radius'], r['ontology_id'], r['target_node'], r['source_node']))
    return results


def _wrap_risk_bucket(direct_items: list[dict], adjacent_items: list[dict]) -> dict:
    return {
        'metric': 'max_blast_radius',
        'non_additive': True,
        'items': direct_items,
        'adjacent_reference': adjacent_items,
    }


def run_xray(
    ontologies,
    skipped_ontologies,
    raw_input_text: str,
    include_adjacent: bool = False,
) -> dict:
    """Execute stateless redacted Portfolio X-Ray over loaded ontologies."""
    sanitized_positions, weight_basis, warnings = parse_redacted_portfolio(raw_input_text)
    index = SecurityIndex(ontologies)

    mapped_agg: dict[str, dict] = {}
    unmapped_agg: dict[tuple[str, str | None], dict] = {}
    ambiguous_agg: dict[tuple[str, str | None], dict] = {}

    for pos in sanitized_positions:
        resolution = index.lookup_ticker(pos.raw_ticker, market_hint=pos.market_hint)
        status = resolution['status']
        norm_key = resolution['normalized_key'] or normalize_ticker(pos.raw_ticker, pos.market_hint)
        if status == 'matched':
            entity: CompanyEntity = resolution['entities'][0]
            slot = mapped_agg.get(entity.entity_key)
            if slot is None:
                mapped_agg[entity.entity_key] = {
                    'entity': entity,
                    'ticker': norm_key,
                    'weight': pos.weight,
                }
            else:
                slot['weight'] += pos.weight
        elif status == 'ambiguous':
            akey = (norm_key, pos.market_hint)
            slot = ambiguous_agg.get(akey)
            if slot is None:
                ambiguous_agg[akey] = {
                    'ticker': norm_key,
                    'market': pos.market_hint,
                    'weight': pos.weight,
                    'candidates': sorted(
                        (_serialize_candidate(c) for c in resolution['candidates']),
                        key=lambda c: (c['company_id'], c['name']),
                    ),
                }
            else:
                slot['weight'] += pos.weight
        else:
            ukey = (norm_key, pos.market_hint)
            slot = unmapped_agg.get(ukey)
            if slot is None:
                unmapped_agg[ukey] = {
                    'ticker': norm_key,
                    'market': pos.market_hint,
                    'weight': pos.weight,
                }
            else:
                slot['weight'] += pos.weight

    mapped_list = sorted(mapped_agg.values(), key=lambda m: (-m['weight'], m['entity'].company_id, m['ticker']))
    unmapped_list = sorted(unmapped_agg.values(), key=lambda u: (-u['weight'], u['ticker']))
    ambiguous_list = sorted(ambiguous_agg.values(), key=lambda a: (-a['weight'], a['ticker']))

    mapped_positions_out = []
    for entry in mapped_list:
        entity = entry['entity']
        direct_cnt = sum(
            1
            for _, company in entity.records
            for exp in (company.get('exposures') or [])
            if exp.get('role') == 'direct'
        )
        adjacent_cnt = sum(
            1
            for _, company in entity.records
            for exp in (company.get('exposures') or [])
            if exp.get('role') == 'adjacent'
        )
        mapped_positions_out.append({
            'ticker': entry['ticker'],
            'company_id': entity.company_id,
            'name': entity.name,
            'market': entity.market,
            'weight': _round_weight(entry['weight']),
            'ontologies': [onto.ontology_id for onto, _ in entity.records],
            'direct_exposure_count': direct_cnt,
            'adjacent_exposure_count': adjacent_cnt,
        })

    unmapped_positions_out = [
        {
            'ticker': u['ticker'],
            'market': u['market'],
            'weight': _round_weight(u['weight']),
        }
        for u in unmapped_list
    ]
    ambiguous_positions_out = [
        {
            'ticker': a['ticker'],
            'market': a['market'],
            'weight': _round_weight(a['weight']),
            'candidates': a['candidates'],
        }
        for a in ambiguous_list
    ]

    mapped_weight = _round_weight(sum(m['weight'] for m in mapped_list))
    unmapped_weight = _round_weight(sum(u['weight'] for u in unmapped_list))
    ambiguous_weight = _round_weight(sum(a['weight'] for a in ambiguous_list))
    total_weight = _round_weight(
        sum(m['weight'] for m in mapped_list)
        + sum(u['weight'] for u in unmapped_list)
        + sum(a['weight'] for a in ambiguous_list)
    )

    all_hits = _collect_exposure_hits(mapped_list)
    direct_hits = [h for h in all_hits if h.role == 'direct']
    adjacent_hits = [h for h in all_hits if h.role == 'adjacent']
    adj_details = bool(include_adjacent)

    by_ontology = _wrap_risk_bucket(
        _build_dimension_items(
            direct_hits,
            lambda h: [(h.ontology_id, (h.ontology_title, h.adapter))],
            lambda k, m, _: {'ontology_id': k, 'ontology_title': m[0], 'adapter': m[1]},
            include_exposures=False,
        ),
        _build_dimension_items(
            adjacent_hits,
            lambda h: [(h.ontology_id, (h.ontology_title, h.adapter))],
            lambda k, m, _: {'ontology_id': k, 'ontology_title': m[0], 'adapter': m[1]},
            include_exposures=adj_details,
        ),
    )

    by_segment = _wrap_risk_bucket(
        _build_dimension_items(
            direct_hits,
            lambda h: [((h.ontology_id, h.segment_id), h.segment_label)],
            lambda k, m, _: {'ontology_id': k[0], 'segment_id': k[1], 'segment_label': m},
            include_exposures=False,
        ),
        _build_dimension_items(
            adjacent_hits,
            lambda h: [((h.ontology_id, h.segment_id), h.segment_label)],
            lambda k, m, _: {'ontology_id': k[0], 'segment_id': k[1], 'segment_label': m},
            include_exposures=adj_details,
        ),
    )

    by_node = _wrap_risk_bucket(
        _build_node_items(direct_hits, include_exposures=True),
        _build_node_items(adjacent_hits, include_exposures=adj_details),
    )

    by_global_alignment = _wrap_risk_bucket(
        _build_dimension_items(
            direct_hits,
            lambda h: [(h.global_alignment or 'unknown', None)],
            lambda k, _m, _: {'global_alignment': k},
            include_exposures=False,
        ),
        _build_dimension_items(
            adjacent_hits,
            lambda h: [(h.global_alignment or 'unknown', None)],
            lambda k, _m, _: {'global_alignment': k},
            include_exposures=adj_details,
        ),
    )

    by_customer_anchor = _wrap_risk_bucket(
        _build_dimension_items(
            direct_hits,
            lambda h: [(anchor, None) for anchor in h.customer_anchors],
            lambda k, _m, _: {'customer_anchor': k},
            include_exposures=False,
        ),
        _build_dimension_items(
            adjacent_hits,
            lambda h: [(anchor, None) for anchor in h.customer_anchors],
            lambda k, _m, _: {'customer_anchor': k},
            include_exposures=adj_details,
        ),
    )

    by_facet = _wrap_risk_bucket(
        _build_dimension_items(
            direct_hits,
            lambda h: [(fid, flabel) for fid, flabel in h.facets],
            lambda k, m, bh: {
                'facet_id': k,
                'facet_label': m,
                'ontologies': sorted({h.ontology_id for h in bh}),
            },
            include_exposures=False,
        ),
        _build_dimension_items(
            adjacent_hits,
            lambda h: [(fid, flabel) for fid, flabel in h.facets],
            lambda k, m, bh: {
                'facet_id': k,
                'facet_label': m,
                'ontologies': sorted({h.ontology_id for h in bh}),
            },
            include_exposures=adj_details,
        ),
    )

    substitution_risks = _wrap_risk_bucket(
        _build_substitution_risk_items(ontologies, by_node['items']),
        _build_substitution_risk_items(ontologies, by_node['adjacent_reference']),
    )

    payload = {
        'schema_version': 1,
        'weight_basis': weight_basis,
        'include_adjacent': adj_details,
        'total_weight': total_weight,
        'input_position_count': len(sanitized_positions),
        'unique_position_count': len(mapped_list) + len(unmapped_list) + len(ambiguous_list),
        'warnings': warnings,
        'notice': XRAY_NOTICE,
        'ontologies': [
            {'id': onto.ontology_id, 'title': onto.title, 'adapter': onto.adapter}
            for onto in ontologies
        ],
        'skipped_ontologies': list(skipped_ontologies),
        'coverage': {
            'additive': True,
            'total_weight': total_weight,
            'mapped_weight': mapped_weight,
            'unmapped_weight': unmapped_weight,
            'ambiguous_weight': ambiguous_weight,
            'mapped_count': len(mapped_list),
            'unmapped_count': len(unmapped_list),
            'ambiguous_count': len(ambiguous_list),
            'mapped_positions': mapped_positions_out,
            'unmapped_positions': unmapped_positions_out,
            'ambiguous_positions': ambiguous_positions_out,
        },
        'by_ontology': by_ontology,
        'by_segment': by_segment,
        'by_node': by_node,
        'by_global_alignment': by_global_alignment,
        'by_customer_anchor': by_customer_anchor,
        'by_facet': by_facet,
        'substitution_risks': substitution_risks,
    }
    if contains_host_path(payload):
        raise ValueError('xray output contains host absolute path')
    return payload
