"""Validate release inputs while retaining the original CSV wire representation."""
import csv
import datetime as dt
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path


@dataclass(frozen=True)
class Request:
    """Typed request values with original strings for prompts and cache hashes."""

    wire: dict[str, str]
    as_of: dt.date
    decision_deadline: dt.date
    budget_usd: Decimal
    secondary_limit_pct: Decimal
    outcome_value_usd: Decimal | None
    incentive_cost_usd: Decimal | None


def amount(value, field, optional=False):
    """Parse finite, nonnegative currency or percentage without coercing blanks."""
    if optional and value == '':
        return None
    try:
        parsed = Decimal(value)
    except (InvalidOperation, TypeError):
        raise ValueError(f'{field} must be a decimal number') from None
    if not parsed.is_finite() or parsed < 0:
        raise ValueError(f'{field} must be finite and nonnegative')
    return parsed


def parse_request(row):
    """Validate one scored row before it reaches tools or the model."""
    for field, prefix in [('case_id', 'case'), ('campaign_id', 'campaign')]:
        if not re.fullmatch(prefix + r'_\d+', row[field]):
            raise ValueError(f'invalid {field}')
    for field in ('question', 'success_event', 'secondary_metric'):
        if not row[field].strip():
            raise ValueError(f'missing {field}')
    if row['objective'] not in ('cost_per_outcome', 'max_confirmed_outcomes', 'net_value'):
        raise ValueError('unsupported objective')
    if row['secondary_operator'] not in ('<=', '>=', '<', '>'):
        raise ValueError('unsupported secondary_operator')
    limit = amount(row['secondary_limit_pct'], 'secondary_limit_pct')
    if limit > 100:
        raise ValueError('secondary_limit_pct must be at most 100')
    return Request(dict(row), dt.date.fromisoformat(row['as_of']),
                   dt.date.fromisoformat(row['decision_deadline']),
                   amount(row['budget_usd'], 'budget_usd'), limit,
                   amount(row['outcome_value_usd'], 'outcome_value_usd', True),
                   amount(row['incentive_cost_usd'], 'incentive_cost_usd', True))


def load_requests(path):
    """Validate CSV rows with line diagnostics and reject duplicate request IDs."""
    requests = []
    seen = set()
    with path.open(newline='', encoding='utf-8-sig') as handle:
        for line, row in enumerate(csv.DictReader(handle), 2):
            try:
                if None in row or any(value is None for value in row.values()):
                    raise ValueError('incorrect field count')
                request = parse_request(row)
                if row['case_id'] in seen:
                    raise ValueError('duplicate case_id')
            except (ValueError, KeyError) as exc:
                raise ValueError(f'{path.name}:{line}: {exc}') from None
            requests.append(request)
            seen.add(row['case_id'])
    return requests


def media_paths(root: Path, value: str) -> list[Path]:
    """Resolve local assets and reject paths escaping the dataset root."""
    paths = []
    for name in value.splitlines():
        if not name.strip():
            continue
        path = Path(name)
        resolved = (root / path).resolve()
        if path.is_absolute() or not resolved.is_relative_to(root):
            raise ValueError('Asset path outside dataset')
        paths.append(resolved)
    return paths


class RequestRow(dict):
    """Expose typed values to tools while keeping the CSV wire format stable."""

    def __init__(self, request):
        """Keep a typed snapshot alongside the JSON-compatible request."""
        super().__init__(request.wire)
        self.parsed = request


def request_amount(request, field, *, optional=False):
    """Read the normalized amount or parse in-memory tool and test inputs."""
    parsed = getattr(request, 'parsed', None)
    raw = request.get(field, '')
    if parsed is not None and raw == parsed.wire.get(field):
        value = getattr(parsed, field)
    else:
        value = amount(str(raw), field, optional)
    return None if value is None else float(value)


def request_date(request, field):
    """Read the normalized date while supporting caller-constructed requests."""
    parsed = getattr(request, 'parsed', None)
    if parsed is not None and request[field] == parsed.wire.get(field):
        return getattr(parsed, field)
    return dt.date.fromisoformat(request[field])
