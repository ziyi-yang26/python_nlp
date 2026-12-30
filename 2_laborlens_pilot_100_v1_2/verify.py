"""驗證本批的檔案、原文位置、切分、分母、四主題與試算表。用 python3 -B verify.py 執行。"""
from pathlib import Path
from collections import Counter,defaultdict
from zipfile import ZipFile
from xml.etree import ElementTree as ET
import json
import pyarrow.parquet as pq
from src.sample_data import BASE, RESULTS, load_json, save_json, digest
from src.schema import Job

def lines(name):
    return list(map(json.loads,(BASE/f'results/json/{name}.jsonl').read_text().splitlines()))

def table(name):
    return pq.read_table(BASE/f'{name}.parquet').to_pylist()

def verify():
    if not __debug__:
        raise RuntimeError('驗證不可使用 -O，請保留斷言檢查')
    data={r['ref']:r for r in table('data/sampled_100')}
    jobs=lines('job_analysis')
    assert len(jobs)==len(data)==100 and {r['ref'] for r in jobs}==set(data)
    assert Counter(j['platform'] for j in jobs)=={'104':50,'HF':50}
    assert len({r['job_uid'] for r in jobs})==len({r['input_hash'] for r in jobs})==100
    assert {j['classification']['category_id'] for j in jobs}==set(range(1,18))
    n_evidence=0
    for j in jobs:
        Job.model_validate(j)
        r=data[j['ref']]
        assert r['clean'].strip() and r['job_uid']==j['job_uid'] and digest(r['clean'])==j['input_hash']
        if j['classification']['category_id']>15:
            assert j['status']=='OUT_OF_SCOPE' and j['work'] is None and j['qualification'] is None
            assert not j['hard_skills'] and not j['soft_skills']
            continue
        assert j['status']=='COMPLETED' and j['work'] and j['qualification']
        q=j['qualification']
        for item in j['hard_skills']+j['soft_skills']+q['certifications']:
            if item.get('skill_source')=='PC_SKILLS':
                assert item['demand_level']=='UNSPECIFIED' and item['sentence_id'] is None
                continue
            assert item['evidence']==r['clean'][item['evidence_start']:item['evidence_end']]
            if 'raw_skill' in item:
                assert item['raw_skill'] in item['evidence']
            n_evidence+=1
        for y in q['experience']:
            assert y['evidence'] in r['clean'] or y['evidence']=='period='+str(r['period'])
        edu=q['education_evidence']
        assert edu in r['clean'] or edu=='optionEdu='+str(r['edu'])
        w=j['work']['mode_evidence']
        assert w in '\n'.join([r['title'],r['location'] or '',r['clean']]) or w=='remoteWorkType='+str(r['remote_code']) or (w=='remote=True' and r['remote'])
    use=[j for j in jobs if j['status']=='COMPLETED']
    assert len(use)==89
    for key,field in [('hard_skills','skill'),('soft_skills','soft_skill')]:
        detail=table('results/parquet/job_'+key)
        pairs={(i['job_uid'],i[field]) for i in detail}
        assert pairs=={(j['job_uid'],x[field]) for j in use for x in j[key]} and len(pairs)==len(detail)
        counts=Counter(i[field] for i in detail)
        totals={i['value']:i['count'] for i in table('results/parquet/analysis_summary') if i['group']=='all' and i['field']==key and i['n']==89}
        assert totals==counts
    sent={(s['job_uid'],s['sentence_id']):s for s in table('data/sentences')}
    tasks=lines('kaggle_input')
    assert len(tasks)==len({(a['job_uid'],a['sentence_id']) for a in tasks})==674
    for a in tasks:
        assert a['text']==sent[a['job_uid'],a['sentence_id']]['text']
    folds=defaultdict(set)
    pred=table('results/parquet/cv_predictions')
    for x in pred:
        folds[x['task'],x['group']].add(x['fold'])
    assert all(len(v)==1 for v in folds.values())
    for metric in load_json(BASE/'results/metrics.json'):
        cl=metric['classes']
        pairs=Counter((x['reference'],x[metric['method'].lower()]) for x in pred if x['task']==metric['task'])
        assert [[pairs[a,b] for b in cl] for a in cl]==metric['matrix']
    # 混淆矩陣固定保留四個類別，即使該類在抽查中沒有樣本。
    matrix={}
    for field in ('mode','degree'):
        vals=Counter((x['truth'],x['pred']) for x in load_json(BASE/'results/audit.json')['details'] if x['task']==field)
        labels=['REMOTE','HYBRID','ON_SITE','UNKNOWN'] if field=='mode' else sorted({v for pair in vals for v in pair})
        matrix[field]=dict(labels=labels,counts=[[vals[a,b] for b in labels] for a in labels])
    # 讀取 Excel 儲存格快取，確認工作表能在不重算時顯示正確筆數。
    book=BASE/'reports/四主題分析與複核.xlsx'
    if book.exists():
        with ZipFile(book) as z:
            assert z.testzip() is None
            for i in range(1,25):
                sheet=ET.fromstring(z.read(f'xl/worksheets/sheet{i}.xml'))
                assert not sheet.findall('.//{*}c[@t="e"]')
                if i==1:
                    assert [int(float(sheet.find(f'.//{{*}}c[@r="C{m}"]/{{*}}v').text)) for m in range(6,19)]==[100,89,28,42,23,61,28,9,61,13,13,6,57]
    # 104 只接受這批資料中有比對依據的值，避免用減一公式外推。
    from src.codes104 import decode,decode_edu
    assert decode_edu('[1,2,3]')==decode_edu('[4,99]')==decode_edu(None)=='UNKNOWN'
    assert decode_edu('[6,5,4,3,2,1]')=='NO_REQUIREMENT'
    for code in (None,1,10,12,-1):
        assert decode(dict(data['J001'],period=code))['period_status']=='UNKNOWN'
    check=load_json(BASE/'results/104_source_check.json')
    assert len(check['checks'])==17 and all(r['match'] for r in check['checks'])
    assert not check['period_not_checked']
    assert len(table('results/parquet/source_104'))==50
    for j in jobs:
        assert j['source_104']==decode(data[j['ref']])
    status=Counter(j['qualification']['years_status'] for j in use)
    assert status==dict(MINIMUM=61,NO_REQUIREMENT=14,UNKNOWN=14)
    assert all(j['qualification']['minimum_years'] is None for j in use if j['qualification']['years_status']!='MINIMUM')
    assert sum(bool(j['review']) for j in jobs)==28
    # 追溯每條證據，包括同技能的重複命中、職稱提示和欄位原值。
    from src.skills12 import detect, SKILLS, merge
    assert len(SKILLS)==224
    assert len(set(x['skill_id'] for x in SKILLS))==224
    evidence=table('results/parquet/skill_evidence')
    grouped=defaultdict(list)
    for e in evidence:
        r=data[e['ref']]
        assert e['job_uid']==r['job_uid']
        if e['skill_source']=='PC_SKILLS':
            assert any(a['description']==e['raw_skill'] and str(a['code'])==e['pc_code'] for a in json.loads(r['pc_skills']))
        elif e['skill_source']=='TITLE':
            assert e['evidence']==r['title']
        else:
            assert e['evidence']==r['clean'][e['evidence_start']:e['evidence_end']]
            assert e['evidence']==sent[e['job_uid'],e['sentence_id']]['text']
        assert e['raw_skill'] in e['evidence']
        grouped[e['ref']].append({k:v for k,v in e.items() if k not in ('ref','job_uid')})
    for j in use:
        assert merge(grouped[j['ref']])==j['hard_skills']
    pc=Counter((j['ref'],str(p['code']),p['description']) for j in use for p in json.loads(data[j['ref']]['pc_skills'] or '[]'))
    seen=Counter((e['ref'],e['pc_code'],e['raw_skill']) for e in evidence if e['skill_source']=='PC_SKILLS')
    pending=load_json(RESULTS/'unmapped_pc.json')
    assert pc==seen+Counter((p['ref'],p['pc_code'],p['raw_skill']) for p in pending)
    desc=table('results/parquet/job_skills_description')
    assert len(desc)==788 and len(table('results/parquet/job_hard_skills'))==898
    assert all(s['skill_source']=='DESCRIPTION' for s in desc)
    assert len({r['ref'] for r in desc})==89
    assert sum(x['demand_level']=='UNSPECIFIED' for j in use for x in j['hard_skills'])==110
    assert not any(r['removed'] for r in load_json(RESULTS/'skill_comparison.json')['changes'])
    # 相似詞、否定情境與網址是容易造成誤判的反例。
    def names(line):
        return {a['name'] for _,a in detect(line)}
    for text,expected in [('VM虛擬機',{'Virtual Machine'}),('VMware',{'VMware'}),('GitHub Copilot',{'GitHub Copilot'}),
                          ('GitHub Actions',{'GitHub Actions'}),('整合性測試',{'Integration Testing'}),
                          ('抗壓性與情緒管理',set()),('https://example.com/python',set()),
                          ('HTTP APIs',{'HTTP','API'}),('有測試經驗且能面對工作壓力',set()),
                          ('C#、C++',{'C#','C++'}),('MS SQL',{'SQL Server'}),('R&D',set())]:
        assert names(text)==expected,(text,names(text))
    result=dict(evidence_by_source=Counter(e['skill_source'] for e in evidence),pc_pending=len(pending),years_status=status,case_matches=len(check['checks']),jobs=len(jobs),in_scope=len(use),evidence_offsets=n_evidence,skill_sentences=len(tasks),
                grouped_predictions=len(pred),audit_matrices=matrix,excel_checked=book.exists())
    save_json(BASE/'results/verification.json',result)
    print(result)

if __name__=='__main__':
    verify()
