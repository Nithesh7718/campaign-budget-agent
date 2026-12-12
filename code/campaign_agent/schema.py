"""Define and validate the scored CSV contract and model plan boundary."""
import math
from typing import Literal, TypedDict


class Scope(TypedDict):
    scope_id: str


class Allocation(TypedDict):
    ad_variant_id: str
    scope: Scope
    allocation_usd: float


class MetricValue(TypedDict):
    name: str
    value: float | None
    unit: str
    status: Literal['confirmed', 'pending', 'unavailable', 'partial_window', 'projected']


class Secondary(MetricValue):
    operator: Literal['<=', '>=', '<', '>']
    limit: float
    meets_limit: bool | None


class DecisionMetric(TypedDict):
    ad_variant_id: str
    scope: Scope
    delivery_ids: list[str]
    primary: MetricValue
    secondary: Secondary


class Creative(TypedDict):
    ad_variant_id: str | None
    element: str
    proposed_change: str
    reference: str | dict[str, object]


class Comparison(TypedDict):
    status: Literal['analyzed', 'proposed']
    comparison_id: str | None
    arms: list[str]
    varied: list[str]
    held_fixed: list[str]


class Citation(TypedDict):
    source_id: str
    detail: str


class Plan(TypedDict):
    case_id: str
    allocations_json: list[Allocation]
    unallocated_budget_usd: float
    decision_metrics_json: list[DecisionMetric]
    creative_recommendations_json: list[Creative]
    comparisons_json: list[Comparison]
    evidence_refs_json: list[Citation]
    rationale: str


FIELDS = list(Plan.__annotations__)
JSON_FIELDS = [field for field in FIELDS if field.endswith('_json')]
STATUSES = {'confirmed', 'pending', 'unavailable', 'partial_window', 'projected'}


def number(value):
    """Recognize finite JSON numbers and exclude booleans."""
    return type(value) in (int, float) and math.isfinite(value)


def strings(value):
    """Check a JSON list of strings without coercion."""
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def check_plan(plan):
    """Validate required fields before arithmetic or CSV serialization."""
    if not isinstance(plan, dict):
        return ['Plan must be an object']
    errors = [f'Missing field: {key}' for key in FIELDS if key not in plan]
    errors.extend(f'Unexpected plan field: {key}' for key in plan.keys() - set(FIELDS))
    for field in JSON_FIELDS:
        value = plan.get(field)
        if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
            errors.append(f'{field} must be an array of objects')
    if errors:
        return errors
    if not isinstance(plan['case_id'], str) or not isinstance(plan['rationale'], str):
        errors.append('case_id and rationale must be strings')
    if not number(plan['unallocated_budget_usd']):
        errors.append('Budget remainder must be numeric')
    for record in plan['allocations_json'] + plan['decision_metrics_json']:
        scope = record.get('scope')
        if not isinstance(record.get('ad_variant_id'), str) or not isinstance(scope, dict) or not isinstance(scope.get('scope_id'), str):
            errors.append('Placement requires string ad_variant_id and scope_id')
    for record in plan['allocations_json']:
        if not number(record.get('allocation_usd')):
            errors.append('allocation_usd must be numeric')
    for record in plan['decision_metrics_json']:
        if not strings(record.get('delivery_ids')):
            errors.append('delivery_ids must be a list of strings')
        for field in ('outcome_report_ids', 'secondary_report_ids'):
            if field in record and not strings(record[field]):
                errors.append(f'{field} must be a list of strings')
        for part in ('primary', 'secondary'):
            metric = record.get(part)
            if not isinstance(metric, dict) or not {'name', 'unit', 'status', 'value'} <= metric.keys():
                errors.append(f'Missing {part} metric fields')
                continue
            if not all(isinstance(metric[k], str) for k in ('name', 'unit', 'status')) or metric['status'] not in STATUSES:
                errors.append(f'Invalid {part} metric labels')
            if metric['value'] is not None and not number(metric['value']):
                errors.append(f'Invalid {part} metric value')
            if part == 'secondary' and (
                not number(metric.get('limit')) or 'meets_limit' not in metric
                or type(metric['meets_limit']) not in (bool, type(None))
                or metric.get('operator') not in ('<=', '>=', '<', '>')
                or ('bounds' in metric and not isinstance(metric['bounds'], dict))
            ):
                errors.append('Invalid secondary constraint fields')
    for record in plan['comparisons_json']:
        if record.get('status') not in ('analyzed', 'proposed') or not all(strings(record.get(k)) for k in ('arms', 'varied', 'held_fixed')):
            errors.append('Invalid comparison status or lists')
        elif record['status'] == 'analyzed':
            if not isinstance(record.get('comparison_id'), str) or not isinstance(record.get('finding'), str):
                errors.append('Analyzed comparison requires an ID and finding')
        elif 'comparison_id' not in record or record['comparison_id'] is not None or not isinstance(record.get('decision_rule'), str):
            errors.append('Proposed comparison requires a null ID and decision rule')
    for record in plan['creative_recommendations_json']:
        reference = record.get('reference')
        valid_reference = isinstance(reference, str) or (
            isinstance(reference, dict) and bool(reference)
        )
        if not all(isinstance(record.get(k), str) for k in ('element', 'proposed_change')) or not valid_reference:
            errors.append('Invalid creative text or reference field')
        if 'ad_variant_id' not in record or type(record['ad_variant_id']) not in (str, type(None)):
            errors.append('Invalid creative ad_variant_id')
    for record in plan['evidence_refs_json']:
        if not all(isinstance(record.get(k), str) for k in ('source_id', 'detail')):
            errors.append('Invalid evidence reference')
    return errors
