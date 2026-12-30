"""只產生分流資料，不匯入 GPU 或語言模型套件。固定 100 筆 v1.2 輸入。"""
from collections import defaultdict,Counter
from itertools import chain
from math import ceil
import json,time
import pyarrow as pa
import pyarrow.parquet as pq
from routing import BASE,CFG,read,save,compact,digest,index_context,assess,decide,versioned_key,PROMPT_HASH,DICT_HASH
OUT=BASE/'results'
PROMPT=(BASE/'config/prompt.txt').read_text(encoding='utf-8')
def table(name):
    return pq.read_table(BASE/'inputs'/f'{name}.parquet').to_pylist()
def emit(folder,name,rows,both=False):
    folder.mkdir(exist_ok=True,parents=True)
    pq.write_table(pa.Table.from_pylist(rows),folder/(name+'.parquet'),compression='zstd')
    if both:
        with (folder/(name+'.jsonl')).open('w',encoding='utf-8') as f:
            for row in rows:
                print(compact(row),file=f)
def inputs():
    jobs={r['ref']:r for r in table('job_classification')}
    samples={r['ref']:r for r in table('sampled_100')}
    assert len(samples)==len(jobs)==100
    active={k for k,v in jobs.items() if v['scope']=='COMPLETED'}
    assert len(active)==89
    cands=[json.loads(x) for x in (BASE/'inputs/kaggle_input.jsonl').read_text().splitlines()]
    sents=table('sentences')
    contexts=index_context(sents)
    ev=defaultdict(list)
    levels=defaultdict(lambda:defaultdict(list))
    outside=[]
    for e in table('skill_evidence'):
        if e['skill_source']!='DESCRIPTION':
            continue
        if e['demand_level']=='EXCLUDED':
            outside.append(e)
            continue
        assert e['ref'] in active
        ev[e['ref'],e['sentence_id'],e['skill']].append(e)
        levels[e['ref'],e['skill']][e['demand_level']].append((e['sentence_id'],e['evidence']))
    emit(OUT,'outside_candidates',outside)
    assert len(cands)==674 and set(t['ref'] for t in cands)==active
    assert len(ev)==1181 and sum(map(len,ev.values()))==1250
    return jobs,samples,cands,contexts,ev,levels

def prepare():
    jobs,samples,cands,contexts,ev,levels=inputs()
    out=[]
    for c in cands:
        ref,sid=c['ref'],c['sentence_id']
        j=jobs[ref]
        assert j['job_uid']==c['job_uid']==samples[ref]['job_uid']
        ctx=contexts[ref,sid]
        identity=dict(ref=ref,job_uid=j['job_uid'],sentence_id=sid,platform=j['platform'],
            category=j['category_name'],title=samples[ref]['title'],target=c['text'],**ctx)
        tasks=[]
        for skill in c['skills']:
            hits=ev[ref,sid,skill]
            assert hits and all(x['evidence']==c['text'] for x in hits)
            rank={'REQUIRED':3,'PREFERRED':2,'MENTIONED':1}
            h=max(hits,key=lambda x:rank[x['demand_level']])
            # 相同技能跨段衝突時，附上相反證據原句，避免只看局部語境。
            opposite={'REQUIRED':'PREFERRED','PREFERRED':'REQUIRED'}.get(h['demand_level'])
            conflict=list(dict.fromkeys(v for i,v in levels[ref,skill].get(opposite,[]) if i!=sid))
            if len({x['demand_level'] for x in hits})>1:
                conflict.append(c['text'])
            a=assess(h,c['skills'],ctx,conflict)
            tasks.append(dict(skill=skill,skill_id=h['skill_id'],occurrences=len(hits),
                raw_skill=h['raw_skill'],v12=h['demand_level'],other_evidence=conflict,**a))
        out.append((identity,tasks))
    return out

def payload(info,tasks):
    # 模型只看原文、職稱和技能，風險分數、參考標註與規則猜測不送入提示。
    earlier=[info['anchor'],*info['linked'],*(e for t in tasks for e in t['other_evidence'])]
    previous=info['previous'] if info['previous']!=info['heading'] else ''
    linked=list(dict.fromkeys(s for s in earlier if s and s not in
        [info['heading'],previous,info['following'],info['target']]))
    return dict(job_title=info['title'],section_title=info['heading'],previous_sentence=previous,
        target_sentence=info['target'],next_sentence=info['following'],related_sentences=linked,
        target_skills=sorted(t['skill'] for t in tasks))

def size(p):
    # 字元以實際緊湊 JSON 字串計，不含外部的任務 ID 或快取索引。
    return len(compact(p))+len(PROMPT)
def key(r):
    return (r['ref'],r['sentence_id'])
def sample_cpu(rows):
    # 每個來源按相同種子抽取，抽查不變更原路徑或增加主推論任務。
    chosen=[]
    for src in ['104','HF']:
        pool=[r for r in rows if r['platform']==src and r['path']=='RULE_DIRECT']
        pool.sort(key=lambda r:digest([CFG['audit_seed'],*key(r)]))
        chosen+=pool[:ceil(len(pool)*CFG['audit_rate'])]
    return chosen
def count(rows,attr):
    return dict(Counter(r[attr] for r in rows))
def run_strategy(name,profile,prepared,baseline):
    folder=OUT/name
    decisions=[]
    sentences=[]
    gpu={}
    mapping=[]
    for info,tasks in prepared:
        batch=[]
        for task in tasks:
            route,reason=decide(task,profile['threshold'])
            label=task['proposed'] if route=='RULE_DIRECT' else None
            decision=dict(**info,**task,path=route,route_reason=reason,cpu_label=label)
            batch.append(decision)
            decisions.append(decision)
        by_path=defaultdict(list)
        for d in batch:
            by_path[d['path']].append(d)
        todo=by_path['LLM_REQUIRED']
        task_id=None
        if todo:
            p=payload(info,todo)
            ck=versioned_key(p)
            task_id='task_'+ck[:24]
            gpu.setdefault(ck,dict(task_id=task_id,cache_key=ck,payload=p))
            mapping.append(dict(task_id=task_id,cache_key=ck,ref=info['ref'],job_uid=info['job_uid'],
                             sentence_id=info['sentence_id'],target_skills=p['target_skills']))
        # 句子路徑用於互斥統計。明細保留混合路徑，人工項即使與 GPU 同句也不會遺漏。
        route='LLM_REQUIRED' if todo else 'HUMAN_REVIEW' if by_path['HUMAN_REVIEW'] else 'RULE_DIRECT'
        sentences.append(dict(**info,path=route,task_id=task_id,max_risk=max(t['risk'] for t in batch),
            reasons=sorted(set(chain.from_iterable(t['reasons'] for t in batch))),
            cpu=[t['skill'] for t in by_path['RULE_DIRECT']],gpu=[t['skill'] for t in todo],
            human=[t['skill'] for t in by_path['HUMAN_REVIEW']]))
    queue=list(gpu.values())
    checks=sample_cpu(sentences)
    emit(folder,'skill_routes',decisions)
    emit(folder,'sentence_routes',sentences)
    emit(folder,'gpu_tasks',queue,True)
    emit(folder,'task_map',mapping)
    emit(folder,'human_review',[r for r in decisions if r['path']=='HUMAN_REVIEW'],True)
    emit(folder,'cpu_direct',[r for r in decisions if r['path']=='RULE_DIRECT'])
    emit(folder,'cpu_audit',checks,True)
    # 固定劃分兩份 JSONL。兩卡各選一份，勿再同時使用完整檔。
    for i in (0,1):
        (folder/f'gpu_part_{i}.jsonl').write_text(''.join(compact(r)+'\n' for r in queue[i::2]),encoding='utf8')
    groups=[]
    for dim in ('platform','category'):
        for group in sorted({s[dim] for s in sentences}):
            sub=[s for s in sentences if s[dim]==group]
            groups.append(dict(dimension=dim,group=group,n=len(sub),jobs=len(set(s['ref'] for s in sub)),paths=count(sub,'path')))
    # 舊 AI 參考答案只做對照，不參與規則判斷，也不代表分流的標準答案。
    refs={(r['job_uid'],r['evidence'],r['skill']):r['label'] for r in read('inputs/silver_demand.json') if r['label']!='EXCLUDED'}
    matched=[(r,refs[r['job_uid'],r['target'],r['skill']]) for r in decisions if (r['job_uid'],r['target'],r['skill']) in refs]
    direct=[(r,label) for r,label in matched if r['path']=='RULE_DIRECT']
    diffs=[dict(ref=r['ref'],sentence_id=r['sentence_id'],skill=r['skill'],label=label,pred=r['cpu_label']) for r,label in direct if label!=r['cpu_label']]
    summary=dict(name=name,threshold=profile['threshold'],sentence_paths=count(sentences,'path'),
        skill_paths=count(decisions,'path'),cpu_labels=count([t for t in decisions if t['cpu_label']],'cpu_label'),
        cpu_audit=len(checks),mixed=sum(sum(bool(s[k]) for k in ('cpu','gpu','human'))>1 for s in sentences),
        gpu_jobs=len({r['ref'] for r in mapping}),requests=len(queue),parts=[len(queue[::2]),len(queue[1::2])],
        cache_duplicates=len(mapping)-len(queue),chars=sum(size(x['payload']) for x in queue),
        baseline_chars=baseline,target_chars=sum(len(q['payload']['target_sentence']) for q in queue),
        reasons=dict(Counter(k for _,k in sorted({(key(t),k) for t in decisions if t['path']=='LLM_REQUIRED' for k in t['reasons']})).most_common()),
        groups=groups,ai_check=dict(matched=len(matched),direct=len(direct),agreed=len(direct)-len(diffs),differences=diffs))
    return summary,decisions,sentences

def main():
    start=time.perf_counter()
    OUT.mkdir(exist_ok=True)
    prepared=prepare()
    baseline=sum(size(payload(info,tasks)) for info,tasks in prepared)
    stats={}
    rows=[]
    skills=[]
    review={}
    for name,profile in CFG['strategies'].items():
        report,detail,summary=run_strategy(name,profile,prepared,baseline)
        stats[name]=report
        print(name,report['sentence_paths'],report['skill_paths'],report['chars'],report['parts'],report['ai_check'])
        if not rows:
            rows=[{k:v for k,v in r.items() if k not in ('path','task_id','cpu','gpu','human')} for r in summary]
            skills=[{k:v for k,v in r.items() if k not in ('path','route_reason','cpu_label')} for r in detail]
        for merged,row in zip(rows,summary,strict=True):
            assert key(merged)==key(row)
            merged[name]=row['path']
            merged[name+'_gpu']=row['gpu']
            if name=='balanced':
                merged.update(cpu=row['cpu'],gpu=row['gpu'],human=row['human'],task_id=row['task_id'])
        for merged,row in zip(skills,detail,strict=True):
            merged[name]=row['path']
            if name=='balanced':
                merged.update(cpu_label=row['cpu_label'],route_reason=row['route_reason'])
        if name=='balanced':
            review['human']=[r for r in detail if r['path']=='HUMAN_REVIEW']
            review['sample']=sample_cpu(summary)
    save(OUT/'summary.json',stats)
    save(OUT/'workbook.json',dict(sentences=rows,skills=skills,**review))
    save(OUT/'manifest.json',dict(config=CFG['version'],files={p.name:digest_bytes(p) for p in (BASE/'inputs').glob('*')},
         prompt_hash=PROMPT_HASH,dictionary_hash=DICT_HASH,route_config=digest(CFG),candidates=len(rows),
         skill_tasks=len(skills),model_invocations=0,elapsed_seconds=time.perf_counter()-start))

def digest_bytes(path):
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()
if __name__=='__main__':
    main()
