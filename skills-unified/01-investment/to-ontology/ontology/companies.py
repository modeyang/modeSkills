"""Read and validate generic company cards and business exposures."""
from datetime import date
from pathlib import Path, PureWindowsPath

import yaml

from .config import check_facets


def load_companies(directory, path, nodes, facets, errors):
    companies = []
    ids = set()
    if not path.is_dir():
        errors.append('paths.companies: directory missing')
        return companies
    for card in sorted(path.glob('*.md')):
        if not card.resolve().is_relative_to(directory.resolve()):
            errors.append(f'{card.name}: company card escapes ontology directory')
            continue
        try:
            text = card.read_text(encoding='utf-8')
            parts = text.split('---', 2)
            if len(parts) != 3 or parts[0].strip():
                raise ValueError('expected YAML frontmatter')
            company = yaml.safe_load(parts[1])
            if not isinstance(company, dict):
                raise ValueError('expected mapping')
        except (OSError, UnicodeError, ValueError, yaml.YAMLError) as exc:
            errors.append(f'{card.name}: {exc}')
            continue
        label = f'{card.name} ({company.get("name", "company")})'
        for field in ('company_id', 'name', 'ticker'):
            if not isinstance(company.get(field), str) or not company[field].strip():
                errors.append(f'{label}.{field}: required string')
        ident = company.get('company_id')
        if isinstance(ident, str):
            if ident in ids:
                errors.append(f'{label}.company_id: duplicate {ident}')
            ids.add(ident)
        exposures = company.get('exposures')
        if not isinstance(exposures, list):
            errors.append(f'{label}.exposures: expected list')
            exposures = []
        business_ids = set()
        assignments = {'direct': set(), 'adjacent': set()}
        for i, exposure in enumerate(exposures):
            if not isinstance(exposure, dict):
                errors.append(f'{label}.exposures[{i}]: expected mapping')
                continue
            node = exposure.get('node')
            context = f'{label} node {node} exposure {exposure.get("business_id", i)}'
            business_id = exposure.get('business_id')
            if not isinstance(business_id, str) or not business_id.strip() or business_id in business_ids:
                errors.append(f'{context}.business_id: required unique string')
            else:
                business_ids.add(business_id)
            if not isinstance(node, str) or node not in nodes:
                errors.append(f'{context}.node: unknown node')
            role = exposure.get('role')
            if role not in ('direct', 'adjacent'):
                errors.append(f'{context}.role: expected direct or adjacent')
            elif isinstance(node, str):
                assignments[role].add(node)
            check_facets(exposure, context, facets, errors)
            if exposure.get('commercial') not in (None, '研发', '验证', '试产', '在售') or 'commercial' not in exposure:
                errors.append(f'{context}.commercial: invalid')
            if not isinstance(exposure.get('revenue_disclosed'), str) or not exposure['revenue_disclosed'].strip():
                errors.append(f'{context}.revenue_disclosed: required string')
            try:
                if not isinstance(exposure.get('as_of'), str):
                    raise ValueError()
                date.fromisoformat(exposure['as_of'])
            except ValueError:
                errors.append(f'{context}.as_of: expected ISO date string')
            if exposure.get('verification_status') not in ('unverified', 'verified', 'disputed', 'outdated'):
                errors.append(f'{context}.verification_status: invalid')
            evidence = exposure.get('evidence')
            if not isinstance(evidence, list) or not evidence:
                errors.append(f'{context}.evidence: expected nonempty list')
                continue
            for value in evidence:
                if (not isinstance(value, str) or not value or Path(value).is_absolute()
                    or PureWindowsPath(value).is_absolute() or PureWindowsPath(value).drive
                    or '..' in Path(value.replace('\\', '/')).parts or '\\' in value
                    or not (directory / value).resolve().is_relative_to(directory.resolve())
                    or not (directory / value).is_file()):
                    errors.append(f'{context}.evidence: invalid or missing {value!r}; use an existing file within the ontology directory')
        for field, role in (('chain_nodes', 'direct'), ('chain_adjacent', 'adjacent')):
            if field in company:
                values = company[field]
                if not isinstance(values, list) or any(not isinstance(v, str) for v in values):
                    errors.append(f'{label}.{field}: expected node list')
                else:
                    for node in sorted(set(values) ^ assignments[role]):
                        errors.append(f'{label} node {node}: {field} disagrees with exposures')
        companies.append(company)
    return companies
