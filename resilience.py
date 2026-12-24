"""Paired telemetry ablation. Every condition sees the same 80 underlying faults."""
import json
from evaluate import HOLDOUT
from signals import scenario, BASE
from engine import investigate

def measure():
    report = {}
    for condition in ('intact','no_logs','no_edges','no_pressure','sparse','sparse_with_decoy'):
        counts = dict(top1=0,top3=0,uncertain=0,no_alert=0,guidance=0,wrong_service_guidance=0)
        misses = []
        for i in range(80):
            target = list(HOLDOUT)[i%8]
            window = scenario(20000+i,target,HOLDOUT,i%3)
            for tick, frame in enumerate(window.frames):
                for service,row in frame.items():
                    if condition.startswith('sparse') or condition=='no_logs':
                        row.log=''
                    if condition.startswith('sparse') or condition=='no_edges':
                        row.failed_calls=[]
                    if condition.startswith('sparse') or condition=='no_pressure':
                        row.pressure=None
                    if condition=='sparse_with_decoy' and tick>=5 and service==list(HOLDOUT)[(i+3)%8]:
                        row.errors,row.ms,row.change_age_s=10,550,120
            result = investigate(window)
            ranked = [s['service'] for s in result['suspects']]
            counts['no_alert'] += not ranked
            counts['uncertain'] += result['uncertain']
            counts['top1'] += target in ranked[:1]
            counts['top3'] += target in ranked[:3]
            if target not in ranked[:1]:
                misses.append(dict(seed=20000+i, target=target, shortlist=ranked[:3]))
            if result['case'] and not result['uncertain']:
                counts['guidance'] += 1
                counts['wrong_service_guidance'] += target not in ranked[:1]
        report[condition] = dict(**counts, misses=misses)
        print(condition, counts)
    return report

if __name__=='__main__':
    (BASE/'docs/ablation.json').write_text(json.dumps(measure(),indent=2))
