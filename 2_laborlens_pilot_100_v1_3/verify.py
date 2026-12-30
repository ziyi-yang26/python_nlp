"""不載入模型。驗證三種策略、快取鍵、分片、人工清單及 Excel 的數字。"""
import json
from collections import Counter
from zipfile import ZipFile
from xml.etree import ElementTree as ET
from run_routing import OUT,BASE,CFG,prepare,read,save,table,versioned_key,key,size,payload,digest_bytes
from routing import decide,assess
import pyarrow.parquet as pq

def lines(p):
    return [json.loads(t) for t in p.read_text().splitlines()]

def main():
    if not __debug__:
        raise RuntimeError('請勿使用 -O，否則無法驗證')
    summary=read('results/summary.json')
    manifest=read('results/manifest.json')
    assert manifest['model_invocations']==0
    for file,h in manifest['files'].items():
        assert digest_bytes(BASE/'inputs'/file)==h
    jobs={j['ref']:j for j in table('sampled_100')}
    assert Counter(j['platform'] for j in jobs.values())=={'104':50,'HF':50}
    prepared=prepare()
    refpairs={(i['ref'],i['sentence_id'],t['skill']) for i,ts in prepared for t in ts}
    assert len(refpairs)==1181
    for info,tasks in prepared:
        text=jobs[info['ref']]['clean']
        for v in ['heading','target','anchor','previous','following']:
            assert info[v].replace('\n','') in text.replace('\n',''),(info['ref'],v,info[v])
        assert all(s in text for s in info['linked'])
        for t in tasks:
            assert all(s in text for s in t['other_evidence'])
    queues=[]
    results={}
    for k,v in summary.items():
        folder=OUT/k
        get=lambda name:pq.read_table(folder/(name+'.parquet')).to_pylist()
        details=get('skill_routes')
        ss=get('sentence_routes')
        assert len(details)==1181 and {(*key(t),t['skill']) for t in details}==refpairs
        assert len(ss)==674 and len({key(s) for s in ss})==674
        assert sum(t['occurrences'] for t in details)==1250
        assert Counter(t['path'] for t in details)==v['skill_paths']
        assert Counter(s['path'] for s in ss)==v['sentence_paths']
        for t in details:
            assert (t['cpu_label'] is not None)==(t['path']=='RULE_DIRECT')
            if t['path']=='RULE_DIRECT' and t['cpu_label']!='EXCLUDED':
                assert not set(t['reasons'])&set(CFG['always_gpu'])
                assert not ('EXAMPLE' in t['reasons'] and t['cpu_label'] in ('PREFERRED','REQUIRED'))
        assert get('cpu_direct')==[t for t in details if t['path']=='RULE_DIRECT']
        assert get('human_review')==[t for t in details if t['path']=='HUMAN_REVIEW']
        assert all(s['path']=='RULE_DIRECT' for s in get('cpu_audit'))
        assert len(get('cpu_audit'))==v['cpu_audit']
        queue=get('gpu_tasks')
        assert queue==lines(folder/'gpu_tasks.jsonl')
        assert queue[::2]==lines(folder/'gpu_part_0.jsonl')
        assert queue[1::2]==lines(folder/'gpu_part_1.jsonl')
        assert len(queue)==len(set(t['cache_key'] for t in queue))==len(set(t['task_id'] for t in queue))==v['requests']
        assert all(versioned_key(t['payload'])==t['cache_key'] for t in queue)
        assert all(set(t['payload'])=={'target_skills','job_title','previous_sentence','target_sentence','next_sentence','section_title','related_sentences'} for t in queue)
        assert sum(size(t['payload']) for t in queue)==v['chars']
        assert v['baseline_chars']==sum(size(payload(i,ts)) for i,ts in prepared)
        queued={r['task_id']:r for r in queue}
        mapped={key(r):r for r in get('task_map')}
        assert set(mapped)=={key(s) for s in ss if s['gpu']}
        assert {(r,n,skill) for (r,n),m in mapped.items() for skill in m['target_skills']}=={(*key(t),t['skill']) for t in details if t['path']=='LLM_REQUIRED'}
        for s in ss:
            if s['gpu']:
                item=queued[mapped[key(s)]['task_id']]
                assert item['payload']['target_skills']==sorted(s['gpu'])
                assert item['payload']['target_sentence']==s['target']
                assert not set(s['cpu']+s['human'])&set(s['gpu'])
        queues.append(set(mapped))
        results[k]=dict(sentences=len(ss),tasks=len(details),requests=len(queue),parts=v['parts'])
    assert queues[0]>=queues[1]>=queues[2]
    # 測試純規則、替代、混合、否定、跨句、缺少標題的基礎示例。
    for text,skill,expected in [('具備 Python 經驗者尤佳。','Python','RULE_DIRECT'),
          ('不要求 AWS 經驗','AWS','LLM_REQUIRED'),('必須熟悉 Python，若懂 SQL 尤佳','SQL','LLM_REQUIRED'),
          ('Python 或 Java 擇一','Python','LLM_REQUIRED'),('DevOps Engineer','DevOps','HUMAN_REVIEW')]:
        r=dict(evidence=text,raw_skill=skill,skill=skill,demand_level='MENTIONED',skill_type='TOOL',confidence_level='HIGH')
        ctx=dict(section='TEXT',anchor='',heading='',linked=[])
        a=assess(r,[skill],ctx,False)
        assert decide(a,40)[0]==expected,(text,a)
    assert versioned_key({'a':'x'})!=versioned_key({'a':'y'})
    book=BASE/'reports/GPU任務分流與複核.xlsx'
    if book.exists():
        with ZipFile(book) as z:
            assert z.testzip() is None
            for i in range(1,11):
                tree=ET.fromstring(z.read(f'xl/worksheets/sheet{i}.xml'))
                assert not tree.findall('.//{*}c[@t="e"]')
                if i==1:
                    for n,k in enumerate(summary,6):
                        observed=[int(float(tree.find(f'.//{{*}}c[@r="{letter}{n}"]/{{*}}v').text)) for letter in 'DEFG']
                        assert observed==[summary[k]['sentence_paths'][p] for p in ('RULE_DIRECT','LLM_REQUIRED','HUMAN_REVIEW')]+[674]
    checks=dict(versions=results,unique_jobs=len(jobs),input_hashes=True,all_routes_covered=True,
                cache_and_shards_verified=True,excel_checked=book.exists(),model_invocations=0)
    save(OUT/'verification.json',checks)
    print(checks)
if __name__=='__main__':
    main()
