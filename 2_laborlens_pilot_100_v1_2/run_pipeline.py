"""在本機執行 100 筆試驗。預設使用凍結樣本，--resample 重新從來源抽取。"""
import argparse
from collections import Counter
from pathlib import Path
import time
import json
import pyarrow.parquet as pq
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, precision_recall_fscore_support
from src import extract,evaluate,schema,codes104
from src.sample_data import BASE,CONFIG,DATA,RESULTS,DEFAULT_SOURCE,load_json,save_json,sample,write_table

def audit(records):
    # AI 逐筆參考抽查。未經人工雙標，與訓練或正式泛化表現分開呈現。
    audit_set=load_json(CONFIG/'silver_check.json')
    lookup={j['ref']:j for j in records}
    details=[]
    for ref,hard,soft,degree,years,mode in audit_set['checks']:
        job=lookup[ref]
        # 沿用原本只查正文的參考標註，避免把 104 補充欄位誤算成假陽性。
        skills={s['skill'] for s in job['hard_skills'] if 'DESCRIPTION' in s['sources']}
        abilities={s['soft_skill_id'] for s in job['soft_skills']}
        q=job['qualification']
        for task,truth,pred in [('degree',degree,q['minimum_degree']),('years',years,q['minimum_years']),('mode',mode,job['work']['work_mode'])]:
            details.append(dict(ref=ref,task=task,label=task,truth=truth,pred=pred))
        for i,skill in enumerate(audit_set['skills'],1):
            details.append(dict(ref=ref,task='hard',label=skill,truth=i in hard,pred=skill in skills))
        for i,label in enumerate(extract.SOFT,1):
            details.append(dict(ref=ref,task='soft',label=label['name'],truth=i in soft,pred=i in abilities))
    scores={}
    for task in ['degree','mode','years','hard','soft']:
        pairs=[(row['truth'],row['pred']) for row in details if row['task']==task]
        a,b=zip(*pairs)
        if task in ('hard','soft'):
            p,r,f,_=precision_recall_fscore_support(a,b,average='binary',zero_division=0)
            scores[task]={'precision':p,'recall':r,'micro_f1':f}
            if task=='soft':
                scores[task]['macro_f1']=f1_score([a[i:i+13] for i in range(0,len(a),13)],
                    [b[i:i+13] for i in range(0,len(b),13)],average='macro',zero_division=0)
        elif task=='years':
            known=[pair for pair in pairs if None not in pair]
            scores[task]={'exact':sum(x==y for x,y in pairs)/len(pairs),
                          'n_numeric':len(known),'mae':mean_absolute_error(*zip(*known))}
        else:
            scores[task]={'accuracy':accuracy_score(a,b),'macro_f1':f1_score(a,b,average='macro')}
    save_json(RESULTS/'audit.json',dict(scores=scores,details=details))
    return scores

def export_tables(rows,sentences,hits,predictions):
    # 以 job_uid 關聯。只有職業表含 100 筆，其他四主題只涵蓋目標職類。
    dest=RESULTS/'parquet'
    def make(name,records):
        write_table(dest/(name+'.parquet'),records)
    def key(j):
        return {k:j[k] for k in ('ref','job_uid','platform')}
    use=[r for r in rows if r['status']=='COMPLETED']
    make('job_classification',[{**key(r),**r['classification'],'scope':r['status']} for r in rows])
    make('source_104',[{**key(r),**r['source_104'],'review':r['review']} for r in rows if r['source_104']])
    make('job_work_modes',[{**key(r),**r['work']} for r in use])
    for field in ['hard_skills','soft_skills','certifications','experience']:
        make('job_'+field,[{**key(r),**item} for r in use for item in
                  (r[field] if field in r else r['qualification'][field])])
    make('job_education',[{**key(r),**{k:v for k,v in r['qualification'].items()
                    if k not in ['certifications','experience','majors']}} for r in use])
    make('job_majors',[{**key(r),'major':value} for r in use for value in r['qualification']['majors']])
    make('skill_evidence',hits)
    make('job_skills_description',[{**key(r),**i} for r in use for i in r['hard_skills'] if 'DESCRIPTION' in i['sources']])
    make('cv_predictions',predictions)
    write_table(DATA/'sentences.parquet',[s for ss in sentences.values() for s in ss])
    # 分母為全體有效目標職缺（含零命中者），不用技能明細列數做分母。
    groups={'all':use}
    for j in use:
        cls=j['classification']
        for value in [j['platform'],cls['category_name'],cls['seniority']]:
            groups.setdefault(value,[]).append(j)
    stats=[]
    for group,sub in groups.items():
        for attr in ['hard_skills','description_skills','soft_skills','minimum_degree','minimum_years','years_status','work_mode','employment_type','majors','certifications']:
            counts=Counter()
            for job in sub:
                q=job['qualification']
                if attr=='description_skills':
                    counts.update(i['skill'] for i in job['hard_skills'] if 'DESCRIPTION' in i['sources'])
                elif attr in ['hard_skills','soft_skills']:
                    counts.update({i.get('skill',i.get('soft_skill')) for i in job[attr]})
                elif attr in ['majors','certifications']:
                    counts.update({i if isinstance(i,str) else i['name'] for i in q[attr]})
                else:
                    value=(q if attr in q else job['work'])[attr]
                    label=str(value) if value is not None else (q['years_status'] if attr=='minimum_years' else 'UNKNOWN')
                    counts[label]+=1
            for k,v in sorted(counts.items(),key=lambda pair:(-pair[1],pair[0])):
                stats.append(dict(group=group,field=attr,value=k,count=v,n=len(sub),rate=v/len(sub)))
    make('analysis_summary',stats)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resample',type=Path,metavar='PROJECT',help=f'用固定種子重抽，原始路徑 {DEFAULT_SOURCE}')
    args=parser.parse_args()
    start=time.perf_counter()
    source=load_json(CONFIG/'silver_roles.json')
    labels={r['job_uid']:r for r in source}
    if args.resample:
        # 先在暫存位置驗證所抽樣本，防止舊標註套用到不同職缺。
        jobs=sample(args.resample,persist=False)
    else:
        jobs=pq.read_table(DATA/'sampled_100.parquet').to_pylist()
    for field in ['job_uid','url','description_hash']:
        assert len(jobs)==len({j[field] for j in jobs})==100
    if any(j['job_uid'] not in labels or labels[j['job_uid']]['description_hash']!=j['description_hash']
           or labels[j['job_uid']]['ref']!=j['ref'] for j in jobs):
        raise ValueError('來源或排序改變，請先重建參考標註。')
    if args.resample:
        write_table(DATA/'sampled_100.parquet',jobs)
    timing={'load':time.perf_counter()-start}
    schema.export()
    names={c['id']:c['name'] for c in load_json(CONFIG/'job_categories.json')}
    write_table(DATA/'cleaned_100.parquet',[{k:v for k,v in r.items() if k not in ['raw','rank']} for r in jobs])
    start_extract=time.perf_counter()
    records=[]
    sentences={}
    hits=[]
    tasks=[]
    unmatched=[]
    for r in jobs:
        uid=r['job_uid']
        role=labels[uid]
        cid=role['category_id']
        use=cid<=15
        ss=extract.split(r)
        sentences[uid]=ss
        assert all(r['clean'][s['start']:s['end']]==s['text'] for s in ss)
        codes=codes104.decode(r)
        flags=[]
        h,soft,q,w=[],[],None,None
        if use:
            h,soft,all_hits,pending=extract.skills(ss,r)
            unmatched.extend(dict(ref=r['ref'],job_uid=uid,**x) for x in pending)
            q=extract.qualifications(r,ss,codes)
            w,flags=extract.work_mode(r,codes)
            if pending:
                flags.append('104 技能原值待核對')
            if not h:
                flags.append('技能字典零命中')
            if q['minimum_years'] is not None and q['minimum_years']>=10:
                flags.append('高年資條件')
            hits.extend(dict(job_uid=uid,ref=r['ref'],**x) for x in all_hits)
            # 僅讓有效正文句進入候選清單；職稱與結構欄位不送推論。
            all_hits=[x for x in all_hits if x['skill_source']=='DESCRIPTION' and x['demand_level']!='EXCLUDED']
            ids={x['sentence_id'] for x in all_hits}
            for s in ss:
                if s['sentence_id'] in ids:
                    tasks.append(dict(job_uid=uid,ref=r['ref'],sentence_id=s['sentence_id'],
                        section=s['section'],text=s['text'],skills=list(dict.fromkeys(x['skill']
                        for x in all_hits if x['sentence_id']==s['sentence_id']))))
        if codes:
            flags.extend(codes104.review_codes(r,codes,q,w))
        if cid!=r['stratum']:
            flags.append('職稱與工作職責分歧')
        if r['ref'] in ['J003','J044','J057','J059','J061','J080']:
            flags.append('跨職類職責')
        obj=dict(job_uid=uid,ref=r['ref'],platform=r['platform'],title=r['title'],source=r['source'],
                 input_hash=r['description_hash'],schema_version='1.2',source_104=codes,
                 classification=dict(category_id=cid,category_name=names[cid],reason=role['reason'],
                    method='AI_SILVER',seniority=extract.seniority(r['title'])),
                 status='COMPLETED' if use else 'OUT_OF_SCOPE',hard_skills=h,soft_skills=soft,
                 qualification=q,work=w,review=flags)
        assert len(h)==len({x['skill'] for x in h})
        assert len(soft)==len({x['soft_skill_id'] for x in soft})
        records.append(schema.Job.model_validate(obj).model_dump())
    timing['extract']=time.perf_counter()-start_extract
    results=RESULTS/'json'
    results.mkdir(exist_ok=True,parents=True)
    for name,rows in [('job_analysis',records),('kaggle_input',tasks)]:
        with (results/f'{name}.jsonl').open('w',encoding='utf8') as output:
            for row in rows:
                print(json.dumps(row,ensure_ascii=False,allow_nan=False),file=output)
    save_json(RESULTS/'unmapped_pc.json',unmatched)
    from src.compare import compare
    compare(records)
    scores=audit(records)
    metrics,pred=evaluate.run(jobs,sentences,labels)
    save_json(RESULTS/'metrics.json',metrics)
    export_tables(records,sentences,hits,pred)
    use={r['job_uid'] for r in records if r['status']=='COMPLETED'}
    summary={'counts':load_json(DATA/'source_counts.json'),'validated':len(records),'target':len(use),
             'flags':sum(bool(x['review']) for x in records),'labels':Counter(r['classification']['category_id'] for r in records),
             'skills':sum(x['skill_source']=='DESCRIPTION' for x in hits),'all_evidence':len(hits),'candidate_sentences':len(tasks)}
    for src in ['104','HF']:
        subset=[r for r in jobs if r['platform']==src and r['job_uid'] in use]
        keys={r['job_uid'] for r in subset}
        all_sent=[s for k in keys for s in sentences[k]]
        selected=[t for t in tasks if t['job_uid'] in keys]
        summary[src]=dict(n=len(subset),raw=sum(len(r['raw']) for r in subset),
                 clean=sum(len(r['clean']) for r in subset),sentences=len(all_sent),selected=len(selected),
                 sentence_chars=sum(len(s['text']) for s in all_sent),candidate_chars=sum(len(s['text']) for s in selected))
    timing['total']=time.perf_counter()-start
    summary['seconds']=timing
    save_json(RESULTS/'summary.json',summary)
    print(summary,scores)
    for m in metrics:
        print(m['task'],m['method'],m['report']['accuracy'],m['report']['macro avg'])
if __name__=='__main__':
    main()
