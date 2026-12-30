"""逐批核對來源，保留頻數與公開清單交叉比對結果，不連網、不改來源。"""
import argparse
import json
from collections import Counter,defaultdict
from pathlib import Path
import pyarrow.parquet as pq
from src.sample_data import CONFIG, DATA, RESULTS, DEFAULT_SOURCE, save_json, load_json
from src.codes104 import CODES,DEGREE_ZH,decode_edu

def run(root):
    refs={o['url'].split('/')[-1]:o['ref'] for o in pq.read_table(DATA/'sampled_100.parquet').to_pylist()
          if o['platform']=='104'}
    latest={}
    counted=Counter()
    remote=Counter()
    seen=set()
    fields=['jobNo','optionEdu','period','remoteWorkType','jobRo','jobName','custName','link',
            'jobAddrNoDesc','fetched_at','description','tags']
    by_field=['optionEdu','period','remoteWorkType','jobRo']
    counts=defaultdict(Counter)
    for file in sorted((root/'104_unique_data').rglob('*.parquet')):
        for part in pq.ParquetFile(file).iter_batches(1024,columns=fields):
            for row in part.to_pylist():
                counted['snapshots']+=1
                tags=json.loads(row['tags'] or '{}') or {}
                hint=(tags.get('remote') or {}).get('desc') if isinstance(tags,dict) else None
                remote[str(row['remoteWorkType']),hint or '無遠端標籤']+=1
                key=row['jobNo']
                if not key:
                    continue
                seen.add(key)
                if not (row.pop('description') or '').strip():
                    continue
                if key not in latest or row['fetched_at']>=latest[key]['fetched_at']:
                    latest[key]=row
    counted.update({'unique':len(seen),'valid':len(latest)})
    # 以來源職缺網址查回本地快照，不以可能重複的職稱連接兩張表。
    by_slug={}
    for r in latest.values():
        slug=json.loads(r['link'])['job'].split('/')[-1]
        by_slug[slug]=r
        for f in by_field:
            counts[f][str(r[f])]+=1
    for case in load_json(CONFIG/'104_public_checks.json'):
        if case['slug'] not in by_slug:
            raise ValueError('缺少比對用快照 '+case['slug'])
    evidence=[]
    for case in load_json(CONFIG/'104_public_checks.json'):
        r=by_slug[case['slug']]
        k=str(r['period'])
        match=(k in CODES['period'] and CODES['period'][k]==case['years']
               and DEGREE_ZH[decode_edu(r['optionEdu'])]==case['minimum'])
        evidence.append(dict(**case,ref=refs.get(case['slug']),title=r['jobName'],company=r['custName'],
            location=r['jobAddrNoDesc'],optionEdu=r['optionEdu'],period=r['period'],match=match))
    unresolved=Counter(r['optionEdu'] for r in latest.values() if decode_edu(r['optionEdu'])=='UNKNOWN')
    by_role=[]
    for code in sorted(counts['jobRo']):
        titles=[r['jobName'] for r in latest.values() if str(r['jobRo'])==code]
        by_role.append(dict(jobRo=code,n=len(titles),full=sum('全職' in t or '正職' in t for t in titles),
          part=sum('兼職' in t or '工讀' in t for t in titles),intern=sum('實習' in t for t in titles)))
    result=dict(version=CODES['version'],counts=counted,frequencies=counts,unresolved_edu=unresolved,
        remote_tags=[dict(code=k,tag=t,n=v) for (k,t),v in sorted(remote.items())],role_titles=by_role,
        checks=evidence,period_not_checked=sorted(set(counts['period'])-{str(x['period']) for x in evidence if x['match']}))
    save_json(RESULTS/'104_source_check.json',result)
    print(counted,'學歷待核',sum(unresolved.values()),'公開案例一致',sum(x['match'] for x in evidence),'/',len(evidence))
    for row in evidence:
        if not row['match']:
            print(row)
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project',type=Path,nargs='?',default=DEFAULT_SOURCE)
    run(parser.parse_args().project)
