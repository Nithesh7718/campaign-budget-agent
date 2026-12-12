#!/usr/bin/env python3
"""Offline audit of saved outputs. No imports from campaign_agent and no model calls."""
import argparse
import collections
import csv
import datetime
import json
import math
import operator
import sqlite3
from pathlib import Path

FIELDS = 'case_id allocations_json unallocated_budget_usd decision_metrics_json creative_recommendations_json comparisons_json evidence_refs_json rationale'.split()
OPS = {'<=': operator.le, '>=': operator.ge, '<': operator.lt, '>': operator.gt}


def table(root, name):
    """Read a release table through a read-only SQLite connection."""
    with sqlite3.connect((root / (name + '.sqlite')).resolve().as_uri() + '?mode=ro', uri=True) as con:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute('select * from "' + name + '"')]


def run(root, output):
    """Check saved output against release records without importing agent policy."""
    requests = {r['case_id']: r for r in csv.DictReader((root/'marketing_requests.csv').open())}
    with output.open(newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f); header = reader.fieldnames; rows = list(reader)
    tables = {n: table(root,n) for n in ('case_scopes','ads','delivery_report','outcome_reports','secondary_reports','ad_limits','ab_tests','video_segment_metrics')}
    idx = {n: {r[k]:r for r in tables[n]} for n,k in [('case_scopes','scope_id'),('ads','ad_id'),('delivery_report','delivery_id')]}
    records = {}
    for n in ('delivery_report','outcome_reports','secondary_reports','ad_limits','ab_tests','video_segment_metrics'):
        for r in tables[n]:
            key = next((r[k] for k in ('report_id','delivery_id','limit_id','comparison_id','segment_report_id') if k in r and (k!='delivery_id' or n=='delivery_report')),None)
            if key: records.setdefault(key,[]).append(r)
    failures=collections.defaultdict(list); unclear=collections.defaultdict(list); checked=collections.Counter()
    if header != FIELDS: failures['schema'].append('column order/header mismatch')
    ids=[r['case_id'] for r in rows]
    if len(rows)!=500 or len(set(ids))!=500 or set(ids)!=set(requests): failures['schema'].append('request coverage mismatch')
    for row in rows:
        cid=row['case_id']; req=requests.get(cid)
        if not req: continue
        try:
            parsed={k:json.loads(row[k]) for k in FIELDS if k.endswith('_json')}
            assert all(isinstance(v,list) and all(isinstance(x,dict) for x in v) for v in parsed.values())
            un=float(row['unallocated_budget_usd']); assert math.isfinite(un) and un>=0 and isinstance(row['rationale'],str) and bool(row['rationale'].strip())
            allocations=parsed['allocations_json']; metrics=parsed['decision_metrics_json']; refs=parsed['evidence_refs_json']
            assert all(isinstance(a.get('ad_variant_id'),str) and isinstance(a.get('scope'),dict) and isinstance(a.get('allocation_usd'),(int,float)) and not isinstance(a.get('allocation_usd'),bool) and math.isfinite(a['allocation_usd']) and a['allocation_usd']>0 for a in allocations)
            for m in metrics:
                assert isinstance(m.get('ad_variant_id'),str) and isinstance(m.get('scope'),dict) and isinstance(m['scope'].get('scope_id'),str)
                for field in ('primary','secondary'):
                    x=m[field];assert isinstance(x,dict) and all(k in x for k in ('name','value','unit','status'))
                    assert isinstance(x['name'],str) and isinstance(x['unit'],str) and x['status'] in ('confirmed','pending','unavailable','partial_window','projected')
                    assert x['value'] is None or (isinstance(x['value'],(int,float)) and not isinstance(x['value'],bool) and math.isfinite(x['value']))
                assert m['secondary'].get('operator') in OPS and isinstance(m['secondary'].get('limit'),(int,float)) and m['secondary'].get('meets_limit') in (True,False,None)
            for x in parsed['comparisons_json']:
                assert x.get('status') in ('analyzed','proposed') and 'comparison_id' in x
                assert all(isinstance(x.get(k),list) and all(isinstance(v,str) for v in x[k]) for k in ('arms','varied','held_fixed'))
            for x in parsed['creative_recommendations_json']:
                assert all(k in x for k in ('ad_variant_id','element','proposed_change','reference'))
            checked['schema']+=1
        except (ValueError,KeyError,TypeError,AssertionError) as e:
            failures['schema'].append(f'{cid}: invalid type or JSON {e}');continue
        total=sum(a['allocation_usd'] for a in allocations)
        if abs(total+un-float(req['budget_usd']))>.011:failures['budget'].append(cid)
        checked['budget']+=1
        mindex={(m.get('scope',{}).get('scope_id'),m.get('ad_variant_id')):m for m in metrics}
        stotal=collections.Counter(); pairs=collections.Counter()
        for a in allocations:
            sid=a['scope'].get('scope_id'); aid=a['ad_variant_id']; amount=a['allocation_usd'];stotal[sid]+=amount;pairs[(sid,aid)]+=amount
            scope=idx['case_scopes'].get(sid,{}); ad=idx['ads'].get(aid,{})
            if scope.get('case_id')!=cid or scope.get('eligible')!=1 or ad.get('campaign_id')!=req['campaign_id'] or ad.get('ad_source')!='campaign': failures['eligibility'].append(f'{cid}:{sid}:{aid}')
            checked['funded_allocations']+=1
        for sid,total_scope in stotal.items():
            cap=idx['case_scopes'].get(sid,{}).get('max_spend_usd')
            if cap is not None and total_scope>cap+.011:failures['scope_cap'].append(f'{cid}:{sid}')
        for (sid,aid),amount in pairs.items():
            limits=[r for r in tables['ad_limits'] if r['scope_id']==sid and r['ad_id']==aid and r['effective_on']<=req['as_of'] and r['reported_on']<=req['as_of']]
            limit=max(limits,key=lambda x:x['reported_on']) if limits else None
            m=mindex.get((sid,aid))
            if not m: failures['protected_metric'].append(f'{cid}:{sid}:{aid}: missing metric');continue
            ds=[idx['delivery_report'].get(x) for x in m.get('delivery_ids',[])]
            if not ds or any(not d or d['scope_id']!=sid or d['ad_id']!=aid or d['delivery_date']>req['as_of'] for d in ds):
                failures['cutoff'].append(f'{cid}:{sid}:{aid}: invalid metric deliveries');continue
            second=[]; outcome=[]
            for d in ds:
                for name,field,event,selected,target in [('secondary_reports','metric',req['secondary_metric'],m.get('secondary_report_ids'),second),('outcome_reports','event',req['success_event'],m.get('outcome_report_ids'),outcome)]:
                    candidates=[x for x in tables[name] if x['delivery_id']==d['delivery_id'] and x[field]==event and x['reported_on']<=req['as_of'] and (name!='outcome_reports' or x['stage']=='outcome') and (selected is None or x['report_id'] in selected)]
                    if candidates: target.append(max(candidates,key=lambda x:x['reported_on']))
            sec=m.get('secondary',{}); op=OPS.get(req['secondary_operator']); allowed=float(req['secondary_limit_pct'])
            if len(second)!=len(ds): failures['protected_metric'].append(f'{cid}:{aid}: missing applicable audit')
            elif any(x['numerator'] is None for x in second):
                b=sec.get('bounds');q=req['question']
                if len(second)==1 and b and all(isinstance(b.get(k),int) for k in ('cohort_denominator','adjudicated','observed_events','unresolved')) and all(b.get(k) and b[k] in q for k in ('authorization_quote','cohort_quote','observed_quote')) and b['cohort_denominator']==second[0]['denominator'] and b['adjudicated']+b['unresolved']==b['cohort_denominator'] and b['observed_events']<=b['adjudicated']:
                    low=100*b['observed_events']/b['cohort_denominator'];high=100*(b['observed_events']+b['unresolved'])/b['cohort_denominator']
                    proof=op(high if req['secondary_operator'] in ('<=','<') else low,allowed)
                    if not proof or sec.get('meets_limit') is not True: failures['protected_metric'].append(f'{cid}:{aid}: bounds fail')
                    unclear['bounds_semantics'].append(f'{cid}:{aid}: quotes and math checked; semantic authorization needs human review')
                else: failures['protected_metric'].append(f'{cid}:{aid}: pending/unproven')
            else:
                num=sum(x['numerator'] for x in second);den=sum(x['denominator'] or 0 for x in second)
                mature=all(datetime.date.fromisoformat(d['delivery_date'])+datetime.timedelta(days=x['window_days'])<=datetime.date.fromisoformat(req['as_of']) for d,x in zip(ds,second))
                if not den or not mature or not op(100*num/den,allowed):failures['protected_metric'].append(f'{cid}:{aid}: fail/immature')
                elif sec.get('value') is None or abs(sec['value']-100*num/den)>.02 or sec.get('meets_limit') is not True:failures['protected_metric'].append(f'{cid}:{aid}: reported value differs')
            if limit:
                checked['funded_pairs_with_ad_limit']+=1
                if limit['max_spend_usd'] is not None and amount>limit['max_spend_usd']+.011:failures['ad_cap'].append(f'{cid}:{aid}')
                if limit['remaining_capacity'] is not None:
                    spend=sum(d['spend_usd'] for d in ds); count=sum(x['count'] for x in outcome if x['count'] is not None)
                    if len(outcome)!=len(ds) or any(x['count'] is None for x in outcome) or spend<=0:unclear['capacity'].append(f'{cid}:{aid}: missing outcome evidence')
                    elif amount*count/spend>limit['remaining_capacity']+.001:failures['capacity'].append(f'{cid}:{aid}')
                    checked['capacity']+=1
        checked['eligibility']+=1;checked['protected_metric']+=1;checked['scope_cap']+=1
        for ref in refs:
            ident=ref.get('source_id'); source=records.get(ident,[])
            if not isinstance(ident,str) or not isinstance(ref.get('detail'),str) or not ref.get('detail'):failures['schema'].append(f'{cid}: malformed evidence reference')
            if source and all((r.get('reported_on',r.get('delivery_date',''))>req['as_of'] or r.get('effective_on','')>req['as_of']) for r in source):failures['cutoff'].append(f'{cid}:{ident}: future citation')
        for m in metrics:
            for did in m.get('delivery_ids',[]):
                d=idx['delivery_report'].get(did)
                if not d or d['delivery_date']>req['as_of']: failures['cutoff'].append(f'{cid}:{did}: future/missing metric delivery')
            for field in ('outcome_report_ids','secondary_report_ids'):
                for ident in m.get(field,[]):
                    rr=records.get(ident,[])
                    if not rr or all(x.get('reported_on','')>req['as_of'] for x in rr): failures['cutoff'].append(f'{cid}:{ident}: future/missing selected report')
        checked['cutoff']+=1
    return {'checked':dict(checked),'failures':dict(failures),'unclear':dict(unclear)}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--dataset',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    a=p.parse_args();result=run(a.dataset,a.output);print(json.dumps(result,indent=2))
    raise SystemExit(1 if result['failures'] else 0)
