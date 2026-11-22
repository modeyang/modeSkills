"""Deterministic security listing normalization and cross-ontology company index."""
from dataclasses import dataclass, field
import re

from .companies import MARKETS, PUBLIC_MARKETS, infer_market_from_ticker, normalize_ticker

CNA_CANONICAL = re.compile(r'^(\d{6})\.(SH|SZ|BJ)$')
HK_CANONICAL = re.compile(r'^(\d{5})\.HK$')


@dataclass
class CompanyEntity:
    entity_key: str
    company_id: str
    name: str
    ticker: str | None
    market: str | None
    company_ids: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    listings: list[dict] = field(default_factory=list)
    records: list[tuple] = field(default_factory=list)  # list of (LoadedOntology, company_dict)


def extract_company_listings(company: dict) -> list[dict]:
    """Extract normalized security listings from a validated company record."""
    listings = []
    seen = set()
    declared_market = company.get('market') if isinstance(company.get('market'), str) else None
    primary_ticker = company.get('ticker')
    if isinstance(primary_ticker, str) and primary_ticker.strip():
        raw = primary_ticker.strip()
        resolved_market = (
            declared_market if declared_market in PUBLIC_MARKETS
            else (infer_market_from_ticker(raw) if declared_market is None else None)
        )
        normalized = normalize_ticker(raw, resolved_market)
        key = (resolved_market, normalized)
        seen.add(key)
        listings.append({
            'ticker': raw,
            'normalized_ticker': normalized,
            'market': resolved_market,
            'primary': True,
        })
    for entry in company.get('listings') or []:
        if not isinstance(entry, dict):
            continue
        raw = entry.get('ticker')
        market = entry.get('market')
        if not isinstance(raw, str) or not raw.strip() or market not in PUBLIC_MARKETS:
            continue
        raw = raw.strip()
        normalized = normalize_ticker(raw, market)
        key = (market, normalized)
        if key in seen:
            continue
        seen.add(key)
        listings.append({
            'ticker': raw,
            'normalized_ticker': normalized,
            'market': market,
            'primary': False,
        })
    return listings


def _bare_codes_for_listing(listing: dict) -> tuple[set[str], set[str]]:
    """Return (exact_bare_digits, stripped_short_digits) for numeric cross-market lookup."""
    exact: set[str] = set()
    short_numeric: set[str] = set()
    canonical = listing['normalized_ticker']
    match = CNA_CANONICAL.fullmatch(canonical)
    if match:
        exact.add(match[1])
        return exact, short_numeric
    match = HK_CANONICAL.fullmatch(canonical)
    if match:
        digits = match[1]
        exact.add(digits)
        short_numeric.add(str(int(digits)))
        return exact, short_numeric
    if canonical.isdigit():
        exact.add(canonical)
        if len(canonical) <= 5:
            short_numeric.add(str(int(canonical)))
    return exact, short_numeric


class SecurityIndex:
    """Cross-ontology index of companies and their normalized Security Listings."""

    def __init__(self, ontologies):
        self.ontologies = list(ontologies)
        self.entities: list[CompanyEntity] = []
        self._market_symbol: dict[tuple[str, str], list[CompanyEntity]] = {}
        self._symbol: dict[str, list[CompanyEntity]] = {}
        self._bare_exact: dict[str, list[tuple[CompanyEntity, dict]]] = {}
        self._bare_short: dict[str, list[tuple[CompanyEntity, dict]]] = {}
        self._build()

    def _build(self):
        # Collect raw records and group by shared public listing key or company_id.
        raw_items = []
        for onto in self.ontologies:
            for company in onto.data.get('companies', []):
                listings = extract_company_listings(company)
                raw_items.append((onto, company, listings))

        parent = list(range(len(raw_items)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

        listing_owner: dict[tuple, int] = {}
        private_owner: dict[str, int] = {}
        for idx, (_, company, listings) in enumerate(raw_items):
            if listings:
                for lst in listings:
                    if lst['market'] in PUBLIC_MARKETS:
                        key = ('market', lst['market'], lst['normalized_ticker'])
                    else:
                        key = ('symbol', lst['normalized_ticker'])
                    if key in listing_owner:
                        union(listing_owner[key], idx)
                    else:
                        listing_owner[key] = idx
            else:
                cid = company.get('company_id')
                if isinstance(cid, str) and cid:
                    if cid in private_owner:
                        union(private_owner[cid], idx)
                    else:
                        private_owner[cid] = idx

        groups: dict[int, list[int]] = {}
        for idx in range(len(raw_items)):
            groups.setdefault(find(idx), []).append(idx)

        for indices in groups.values():
            first_onto, first_company, _ = raw_items[indices[0]]
            merged_listings = []
            seen_listings = set()
            company_ids = []
            names = []
            records = []
            primary_ticker = None
            primary_market = None
            for idx in indices:
                onto, company, listings = raw_items[idx]
                records.append((onto, company))
                cid = company.get('company_id')
                if isinstance(cid, str) and cid and cid not in company_ids:
                    company_ids.append(cid)
                name = company.get('name')
                if isinstance(name, str) and name and name not in names:
                    names.append(name)
                if primary_ticker is None and isinstance(company.get('ticker'), str) and company['ticker'].strip():
                    primary_ticker = company['ticker'].strip()
                if primary_market is None and isinstance(company.get('market'), str):
                    primary_market = company['market']
                for lst in listings:
                    lkey = (lst['market'], lst['normalized_ticker'])
                    if lkey not in seen_listings:
                        seen_listings.add(lkey)
                        merged_listings.append(dict(lst))
            if primary_market is None and merged_listings:
                primary_market = merged_listings[0]['market']
            entity = CompanyEntity(
                entity_key=company_ids[0] if company_ids else f'entity-{indices[0]}',
                company_id=company_ids[0] if company_ids else '',
                name=names[0] if names else '',
                ticker=primary_ticker,
                market=primary_market,
                company_ids=company_ids,
                names=names,
                listings=merged_listings,
                records=records,
            )
            self.entities.append(entity)
            self._index_entity(entity)

    def _index_entity(self, entity: CompanyEntity):
        for lst in entity.listings:
            canonical = lst['normalized_ticker']
            market = lst['market']
            if market in PUBLIC_MARKETS:
                bucket = self._market_symbol.setdefault((market, canonical), [])
                if entity not in bucket:
                    bucket.append(entity)
            sym_bucket = self._symbol.setdefault(canonical, [])
            if entity not in sym_bucket:
                sym_bucket.append(entity)
            exact_bare, short_bare = _bare_codes_for_listing(lst)
            for code in exact_bare:
                self._bare_exact.setdefault(code, []).append((entity, lst))
            for code in short_bare:
                self._bare_short.setdefault(code, []).append((entity, lst))

    def lookup_ticker(self, raw_query: str, market_hint: str | None = None) -> dict:
        """Resolve a ticker/code query deterministically with explicit ambiguity handling."""
        if market_hint is not None and market_hint not in PUBLIC_MARKETS:
            raise ValueError(f'market: expected one of {" / ".join(PUBLIC_MARKETS)}; got {market_hint!r}')
        raw = raw_query.strip().upper()
        if not raw:
            return {'status': 'not_found', 'normalized_key': '', 'entities': [], 'candidates': []}

        if market_hint is not None:
            normalized = normalize_ticker(raw, market_hint)
            entities = self._market_symbol.get((market_hint, normalized), [])
            return self._finalize(entities, normalized)

        inferred = infer_market_from_ticker(raw)
        if inferred is not None:
            normalized = normalize_ticker(raw, inferred)
            entities = self._market_symbol.get((inferred, normalized), [])
            if not entities:
                entities = self._symbol.get(normalized, [])
            return self._finalize(entities, normalized)

        if raw.isdigit():
            hits: dict[int, tuple[CompanyEntity, dict]] = {}
            for entity, lst in self._bare_exact.get(raw, []):
                hits.setdefault(id(entity), (entity, lst))
            if len(raw) <= 5:
                for entity, lst in self._bare_short.get(str(int(raw)), []):
                    hits.setdefault(id(entity), (entity, lst))
            matched_pairs = list(hits.values())
            if len(matched_pairs) == 1:
                entity, lst = matched_pairs[0]
                return {'status': 'matched', 'normalized_key': lst['normalized_ticker'], 'entities': [entity], 'candidates': []}
            if len(matched_pairs) > 1:
                return {
                    'status': 'ambiguous',
                    'normalized_key': raw,
                    'entities': [],
                    'candidates': [entity for entity, _ in matched_pairs],
                }
            return {'status': 'not_found', 'normalized_key': raw, 'entities': [], 'candidates': []}

        normalized = normalize_ticker(raw, None)
        entities = self._symbol.get(normalized, [])
        return self._finalize(entities, normalized)

    def _finalize(self, entities: list[CompanyEntity], normalized_key: str) -> dict:
        if len(entities) == 1:
            return {'status': 'matched', 'normalized_key': normalized_key, 'entities': entities, 'candidates': []}
        if len(entities) > 1:
            return {'status': 'ambiguous', 'normalized_key': normalized_key, 'entities': [], 'candidates': entities}
        return {'status': 'not_found', 'normalized_key': normalized_key, 'entities': [], 'candidates': []}

    def lookup_query(self, raw_query: str) -> dict:
        """Resolve a company_id or company name query (includes PRIVATE entities)."""
        needle = raw_query.strip().lower()
        if not needle:
            return {'status': 'not_found', 'normalized_key': '', 'entities': [], 'candidates': []}

        exact = [
            entity for entity in self.entities
            if any(cid.lower() == needle for cid in entity.company_ids)
            or any(name.lower() == needle for name in entity.names)
        ]
        if exact:
            exact.sort(key=lambda e: (e.company_id, e.name))
            return {'status': 'matched', 'normalized_key': needle, 'entities': exact, 'candidates': []}

        partial = [
            entity for entity in self.entities
            if any(needle in cid.lower() for cid in entity.company_ids)
            or any(needle in name.lower() for name in entity.names)
        ]
        if partial:
            partial.sort(key=lambda e: (e.company_id, e.name))
            return {'status': 'matched', 'normalized_key': needle, 'entities': partial, 'candidates': []}

        return {'status': 'not_found', 'normalized_key': needle, 'entities': [], 'candidates': []}
