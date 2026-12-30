"""固定舊版輸出做逐筆對照。開發檢查只比較工作描述，避免混用來源。"""
from collections import Counter
import json
from .sample_data import BASE,CONFIG,RESULTS,load_json,save_json,write_table

def compare(rows):
    old={j['ref']:j for j in map(json.loads,(BASE/'baseline/v1_1.jsonl').read_text().splitlines())}
    current={j['ref']:j for j in rows}
    assert set(old)==set(current)
    for ref,j in current.items():
        for field in ('job_uid','input_hash','status','classification','soft_skills','work','qualification'):
            assert old[ref][field]==j[field],(ref,field)
    active=[k for k,j in current.items() if j['status']=='COMPLETED']
    delta=[]
    for k in active:
        j=current[k]
        before={s['skill'] for s in old[k]['hard_skills']}
        text={s['skill'] for s in j['hard_skills'] if 'DESCRIPTION' in s['sources']}
        pc={s['skill'] for s in j['hard_skills'] if 'PC_SKILLS' in s['sources']}
        delta.append(dict(ref=k,platform=j['platform'],before=len(before),description=len(text),combined=len(text|pc),
            added=sorted(text-before),removed=sorted(before-text),pc_only=sorted(pc-text),shared=sorted(text&pc)))
    # 分來源、分口徑比較職缺覆蓋率、配對數與工具/平台覆蓋，分母恆定。
    kinds={a['name']:a['skill_type'] for a in load_json(CONFIG/'hard_skills.json')}
    stats=[]
    ranking=[]
    for group in ['ALL','104','HF']:
        sub=[k for k in active if group in ['ALL',current[k]['platform']]]
        for scope in ['before','description','combined']:
            idx=old if scope=='before' else current
            by={k:[s for s in idx[k]['hard_skills'] if scope!='description' or 'DESCRIPTION' in s['sources']] for k in sub}
            counts=Counter(x['skill'] for vals in by.values() for x in vals)
            hit=sum(bool(v) for v in by.values())
            tools=sum(any(kinds[x['skill']] in ('TOOL','PLATFORM') for x in v) for v in by.values())
            stats.append(dict(group=group,scope=scope,n=len(sub),hits=hit,rate=hit/len(sub),pairs=sum(counts.values()),
                       tool_jobs=tools,distinct=len(counts),levels=Counter(x['demand_level'] for v in by.values() for x in v),
                       types=Counter(kinds[x['skill']] for v in by.values() for x in v)))
            for name,n in counts.most_common():
                ranking.append(dict(group=group,scope=scope,skill=name,skill_type=kinds[name],jobs=n,n=len(sub),rate=n/len(sub)))
    checks=load_json(CONFIG/'skill_review_12.json')
    details=[]
    scores={}
    for version,values in [('before',old),('description',current)]:
        cm=Counter()
        for ref,positive in checks['positives'].items():
            pred={s['skill'] for s in values[ref]['hard_skills'] if s.get('skill_source','DESCRIPTION')=='DESCRIPTION'}
            for i,name in enumerate(checks['skills'],1):
                truth=i in positive
                found=name in pred
                flag=('T' if truth==found else 'F')+('P' if found else 'N')
                cm[flag]+=1
                details.append(dict(version=version,ref=ref,skill=name,expected=truth,found=found,result=flag))
        tp=cm['TP']
        scores[version]=dict(cm,precision=tp/(tp+cm['FP']),recall=tp/(tp+cm['FN']),f1=2*tp/(2*tp+cm['FP']+cm['FN']))
    write_table(RESULTS/'parquet/skill_comparison.parquet',ranking)
    report=dict(stats=stats,changes=delta,checks=scores,details=details)
    save_json(RESULTS/'skill_comparison.json',report)
    return report

if __name__=='__main__':
    out=compare(list(map(json.loads,(RESULTS/'json/job_analysis.jsonl').read_text().splitlines())))
    for i in out['stats']:
        print(i)
    print(out['checks'],[r for r in out['details'] if r['version']=='description' and r['result'].startswith('F')])
