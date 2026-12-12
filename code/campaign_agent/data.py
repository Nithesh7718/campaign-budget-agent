"""Read-only, cutoff-aware evidence tools. No sample answers are consumed."""
import datetime as dt
import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from pathlib import Path
from .inputs import RequestRow, load_requests, request_amount, request_date

TABLES = ('ads', 'case_scopes', 'delivery_report', 'outcome_reports',
          'secondary_reports', 'ad_limits', 'ab_tests', 'video_segment_metrics')


def latest(rows, keys):
    """Pick the latest visible snapshot for each group without summing revisions."""
    result = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key not in result or row['reported_on'] > result[key]['reported_on']:
            result[key] = row
    return list(result.values())


class Corpus:
    def __init__(self, root):
        """Load and index the local release tables for request-scoped retrieval."""
        self.root = Path(root).resolve()
        self.tables = {}
        for table in TABLES:
            path = self.root / (table + '.sqlite')
            with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as conn:
                conn.row_factory = sqlite3.Row
                self.tables[table] = [dict(r) for r in conn.execute('SELECT * FROM ' + table)]
        self.ads = {r['ad_id']: r for r in self.tables['ads']}
        self.scopes = {r['scope_id']: r for r in self.tables['case_scopes']}
        self.deliveries = {r['delivery_id']: r for r in self.tables['delivery_report']}
        self.briefs = {}
        for path in sorted((self.root / 'campaign_briefs').glob('*.md')):
            text = path.read_text()
            for campaign in re.findall(r'campaign_\d+', text):
                self.briefs[campaign] = {'path': str(path.relative_to(self.root)), 'text': text}
        self.by_delivery = {}
        for table in ('outcome_reports', 'secondary_reports', 'video_segment_metrics'):
            index = defaultdict(list)
            for row in self.tables[table]:
                index[row['delivery_id']].append(row)
            self.by_delivery[table] = index

    def requests(self, name='marketing_requests.csv'):
        """Return validated request rows in release order."""
        return [RequestRow(request) for request in load_requests(self.root / name)]

    def visible(self, rows, cutoff):
        """Filter out unpublished rows to prevent look-ahead."""
        return [r for r in rows if r.get('reported_on', cutoff) <= cutoff]

    def records(self, delivery_id, cutoff):
        """Find cutoff-visible performance records for one delivery."""
        return {t: self.visible(index.get(delivery_id, []), cutoff)
                for t, index in self.by_delivery.items()}

    def metrics(self, request, delivery_ids, outcome_event=None, contribution_per_outcome_usd=None,
                outcome_report_ids=None, secondary_report_ids=None):
        """Pool explicitly selected deliveries, never pool repeated snapshots."""
        cutoff = request['as_of']
        event = outcome_event or request['success_event']
        deliveries = [self.deliveries[x] for x in delivery_ids]
        if not deliveries or any(d['delivery_date'] > cutoff for d in deliveries):
            raise ValueError('Empty or future delivery selection')
        if len(set(delivery_ids)) != len(delivery_ids):
            raise ValueError('Duplicate deliveries cannot be pooled')
        outcomes, secondary = [], []
        available_outcomes, available_secondary = set(), set()
        missing_outcome = missing_secondary = False
        for d in deliveries:
            records = self.records(d['delivery_id'], cutoff)
            candidates_o = [r for r in records['outcome_reports'] if r['event'] == event and r['stage'] == 'outcome']
            candidates_s = [r for r in records['secondary_reports'] if r['metric'] == request['secondary_metric']]
            available_outcomes.update(r['report_id'] for r in candidates_o)
            available_secondary.update(r['report_id'] for r in candidates_s)
            o = latest([r for r in candidates_o if outcome_report_ids is None or r['report_id'] in outcome_report_ids], ['delivery_id', 'event'])
            s = latest([r for r in candidates_s if secondary_report_ids is None or r['report_id'] in secondary_report_ids], ['delivery_id', 'metric'])
            missing_outcome |= not bool(o)
            missing_secondary |= not bool(s)
            outcomes.extend(o)
            secondary.extend(s)
        if outcome_report_ids is not None and not set(outcome_report_ids).issubset(available_outcomes):
            raise ValueError('Selected outcome report is future, unretrieved, or not the requested event/delivery')
        if secondary_report_ids is not None and not set(secondary_report_ids).issubset(available_secondary):
            raise ValueError('Selected secondary report is future, unretrieved, or not the requested metric/delivery')
        spend = sum(d['spend_usd'] for d in deliveries)
        count = None if missing_outcome or any(o['count'] is None for o in outcomes) else sum(o['count'] for o in outcomes)
        numerator = None if missing_secondary or any(s['numerator'] is None for s in secondary) else sum(s['numerator'] for s in secondary)
        denominator = None if missing_secondary or any(s['denominator'] is None for s in secondary) else sum(s['denominator'] for s in secondary)
        ostatus = 'unavailable' if missing_outcome else ('pending' if count is None else 'confirmed')
        sstatus = 'unavailable' if missing_secondary else ('pending' if numerator is None else 'confirmed')
        if sstatus == 'confirmed' and any(
            dt.date.fromisoformat(self.deliveries[s['delivery_id']]['delivery_date']) + dt.timedelta(days=s['window_days']) > request_date(request, "as_of")
            for s in secondary
        ):
            sstatus = 'partial_window'
        rate = 100 * numerator / denominator if numerator is not None and denominator else None
        if rate is None and sstatus == 'confirmed':
            sstatus = 'unavailable'
        limit = request_amount(request, 'secondary_limit_pct')
        operator = request['secondary_operator']
        if operator not in ('<=', '>=', '<', '>'):
            raise ValueError('Unsupported secondary operator')
        meets = None if rate is None or sstatus != 'confirmed' else {
            '<=': rate <= limit, '>=': rate >= limit, '<': rate < limit, '>': rate > limit
        }[operator]
        primary = None
        objective = request['objective']
        if count is not None:
            if objective == 'cost_per_outcome':
                primary = spend / count if count else None
            elif objective == 'max_confirmed_outcomes':
                primary = count
            elif objective == 'net_value':
                contribution = contribution_per_outcome_usd
                if contribution is None and request.get('outcome_value_usd'):
                    contribution = request_amount(request, 'outcome_value_usd') - (request_amount(request, 'incentive_cost_usd', optional=True) or 0)
                if contribution is not None:
                    primary = count * float(contribution) - spend
        primary_metric = {'name': objective, 'value': primary,
                          'unit': 'count' if objective == 'max_confirmed_outcomes' else 'USD',
                          'status': ostatus if primary is not None or count is None else 'unavailable'}
        if objective == 'net_value' and contribution_per_outcome_usd is not None:
            primary_metric.update(contribution_per_outcome_usd=contribution_per_outcome_usd,
                                  economic_formula='qualifying_outcomes * contribution_per_outcome_usd - spend_usd')
        result = {'delivery_ids': delivery_ids, 'spend_usd': spend,
                'qualifying_outcomes': count, 'outcome_event': event,
                'primary': primary_metric,
                'secondary': {'name': request['secondary_metric'], 'value': rate,
                              'unit': 'percent', 'status': sstatus, 'operator': operator,
                              'limit': limit, 'meets_limit': meets,
                              'numerator': numerator, 'denominator': denominator},
                'source_ids': [r['report_id'] for r in outcomes + secondary] + delivery_ids,
                'measurement_definitions': [r['measurement_definition'] for r in outcomes]}
        if outcome_report_ids is not None:
            result['outcome_report_ids'] = outcome_report_ids
        if secondary_report_ids is not None:
            result['secondary_report_ids'] = secondary_report_ids
        return result

    def evidence(self, request):
        """Assemble the request bundle with citations and comparison arms."""
        cutoff = request['as_of']
        scopes = [r for r in self.tables['case_scopes'] if r['case_id'] == request['case_id']]
        scope_ids = {r['scope_id'] for r in scopes}
        deliveries = [r for r in self.tables['delivery_report']
                      if r['scope_id'] in scope_ids and r['delivery_date'] <= cutoff]
        # Explicit references may point to a peer extract outside case scopes.
        for ident in re.findall(r'\bdelivery_\d+\b', request['question']):
            row = self.deliveries.get(ident)
            if row and row['delivery_date'] <= cutoff and row not in deliveries:
                deliveries.append(row)
        ids = {r['delivery_id'] for r in deliveries}
        comparisons = [r for r in self.tables['ab_tests']
                       if r['delivery_id'] in ids and r['reported_on'] <= cutoff]
        comparison_ids = {r['comparison_id'] for r in comparisons}
        comparisons = [r for r in self.tables['ab_tests']
                       if r['comparison_id'] in comparison_ids and r['reported_on'] <= cutoff]
        for row in comparisons:
            d = self.deliveries[row['delivery_id']]
            if d['delivery_date'] <= cutoff and d['delivery_id'] not in ids:
                deliveries.append(d)
                ids.add(d['delivery_id'])
        ad_ids = {r['ad_id'] for r in deliveries}
        ad_ids.update(r['ad_id'] for r in self.tables['ads'] if r['campaign_id'] == request['campaign_id'])
        records = {r['delivery_id']: self.records(r['delivery_id'], cutoff) for r in deliveries}
        limits = latest([r for r in self.tables['ad_limits'] if r['scope_id'] in scope_ids
                         and r['reported_on'] <= cutoff and r['effective_on'] <= cutoff], ['scope_id', 'ad_id'])
        metrics = [dict(ad_variant_id=d['ad_id'], scope={'scope_id': d['scope_id']},
                        **self.metrics(request, [d['delivery_id']])) for d in deliveries]
        return {'request': request, 'brief': self.briefs[request['campaign_id']],
                'scopes': scopes, 'reference_scopes': [self.scopes[s] for s in {d['scope_id'] for d in deliveries} - scope_ids],
                'ads': [self.ads[a] for a in sorted(ad_ids)], 'deliveries': deliveries,
                'reports': records, 'ad_limits': limits, 'comparisons': comparisons,
                'computed_metrics': metrics,
                'warning': 'Latest reports are snapshots, not additive. Counts with null are pending; measured zero is zero. No future reports are exposed. A net_value with null primary requires interpreting the signed terms in the request.'}

    def fingerprint(self):
        """Hash release metadata and tables to qualify cached plans."""
        h = hashlib.sha256()
        for path in sorted(self.root.rglob('*')):
            if path.is_file() and path.suffix in ('.csv', '.sqlite', '.md'):
                h.update(str(path.relative_to(self.root)).encode())
                h.update(path.read_bytes())
        return h.hexdigest()
