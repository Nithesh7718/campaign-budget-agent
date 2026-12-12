#!/usr/bin/env python3
"""Offline ablation and budget perturbation. Never calls a model endpoint."""
import argparse
import copy
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'code'))
from campaign_agent.data import Corpus
from campaign_agent.agent import run_case
from campaign_agent.planning import allocate

class Stub:
    def __init__(self, content):
        """Set the fixed response used in the ablation."""
        self.calls = []
        self.content = content
    def complete(self,*args,**kwargs):
        """Return the fixed fixture without contacting a model."""
        self.calls.append({'purpose':'offline_stub','usage':{}})
        return {'role':'assistant','content':self.content}

def main():
    """Exercise model ablation and allocator perturbations without paid calls."""
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args(); corpus=Corpus(args.dataset);requests=corpus.requests()
    with args.output.open(newline='') as f: rows={r['case_id']:r for r in csv.DictReader(f)}
    for content in ('{}',''):
        produced=0
        fallbacks=0
        for request in requests[:10]:
            trace=run_case(corpus,request,Stub(content),max_steps=2)
            produced += trace['status'] == 'complete'
            fallbacks += trace['status'] == 'fallback'
        print('stub',repr(content),'requests',10,'accepted_plans',produced,'fallbacks',fallbacks,'comparable_output_fields',produced*8)
    count=0
    for request in requests:
        row=rows[request['case_id']]; allocations=json.loads(row['allocations_json']); metrics=json.loads(row['decision_metrics_json'])
        if len(allocations)!=1:continue
        key=(allocations[0]['scope']['scope_id'],allocations[0]['ad_variant_id'])
        metric=next((m for m in metrics if (m.get('scope',{}).get('scope_id'),m.get('ad_variant_id'))==key and m.get('delivery_ids')),None)
        if not metric or request['objective']=='net_value' or metric['secondary']['status']!='confirmed':continue
        evidence=corpus.evidence(request); candidate={'delivery_ids':metric['delivery_ids']}
        for field in ('outcome_report_ids','secondary_report_ids'):
            if field in metric:candidate[field]=metric[field]
        before=allocate(corpus,request,evidence,[candidate]);altered=copy.deepcopy(request);altered['budget_usd']=str(float(request['budget_usd'])/2)
        after=allocate(corpus,altered,evidence,[candidate])
        b=sum(a['allocation_usd'] for a in before['allocations']);a=sum(x['allocation_usd'] for x in after['allocations'])
        if not 0<=a<b:continue
        print(request['case_id'],'budget',request['budget_usd'],'->',altered['budget_usd'],'helper allocation',b,'->',a,'saved allocation',allocations[0]['allocation_usd'],'unallocated',before['unallocated_budget_usd'],'->',after['unallocated_budget_usd'])
        count+=1
        if count==3:break
    if count!=3:raise SystemExit('Fewer than three testable perturbations')

if __name__=='__main__':main()
