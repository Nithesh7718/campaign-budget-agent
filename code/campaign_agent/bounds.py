"""Request-authorized fixed-cohort bounds; pending measurements stay pending."""
from .inputs import request_amount
import math


def apply_bounds(request, actual, spec):
    """Check fixed-cohort evidence and compute a conservative rate bound."""
    fields = ('cohort_denominator', 'adjudicated', 'observed_events', 'unresolved')
    values = {key: spec[key] for key in fields}
    if any(not isinstance(n,int) or isinstance(n,bool) or n < 0 for n in values.values()):
        raise ValueError('Cohort counts must be nonnegative integers')
    denominator, adjudicated, observed, unresolved = (values[k] for k in fields)
    if denominator <= 0 or adjudicated + unresolved != denominator or observed > adjudicated:
        raise ValueError('Fixed cohort must partition into adjudicated and unresolved records')
    if actual.get('denominator') != denominator:
        raise ValueError('Bound denominator differs from the retrieved secondary audit')
    for key in ('authorization_quote', 'cohort_quote', 'observed_quote'):
        quote = spec.get(key)
        if not isinstance(quote,str) or not quote or quote not in request['question']:
            raise ValueError('Bounds require exact request evidence: ' + key)
    if actual.get('numerator') is not None and not observed <= actual['numerator'] <= observed + unresolved:
        raise ValueError('Retrieved audit contradicts the proposed cohort bounds')
    low, high = 100 * observed / denominator, 100 * (observed + unresolved) / denominator
    limit, operator = request_amount(request, 'secondary_limit_pct'), request['secondary_operator']
    if operator == '<=':
        meets = True if high <= limit else (False if low > limit else None)
        tolerated = math.floor(limit * denominator / 100 + 1e-10) - observed
    elif operator == '<':
        meets = True if high < limit else (False if low >= limit else None)
        tolerated = math.ceil(limit * denominator / 100 - 1e-10) - 1 - observed
    elif operator == '>=':
        meets = True if low >= limit else (False if high < limit else None)
        tolerated = None
    elif operator == '>':
        meets = True if low > limit else (False if high <= limit else None)
        tolerated = None
    else:
        raise ValueError('Unsupported bound operator')
    bounds = dict(values, denominator_fixed=True, max_events_per_unresolved=1,
                  best_case_pct=low, worst_case_pct=high,
                  max_additional_events_tolerated=max(0,tolerated) if tolerated is not None else None,
                  authorization_quote=spec['authorization_quote'], cohort_quote=spec['cohort_quote'], observed_quote=spec['observed_quote'])
    result = dict(actual)
    result.update(meets_limit=meets, authorization_basis='fixed_cohort_bound', bounds=bounds)
    return result
