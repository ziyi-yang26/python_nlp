"""v1.3 分流引擎，只用 CPU。以技能逐一決策，保留舊版證據以便稽核。"""
import re, json, hashlib
from pathlib import Path
from collections import defaultdict
BASE=Path(__file__).resolve().parent
def read(path):
    return json.loads((BASE/path).read_text(encoding='utf-8'))
CFG=read('config/routing.json')
RX={k:re.compile(v,re.I) for k,v in CFG['patterns'].items()}
def match(key,text):
    return bool(RX[key].search(text))
def compact(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def digest(obj):
    return hashlib.sha256(compact(obj).encode()).hexdigest()
def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')

def index_context(sentences):
    # 依職缺隔離，延用 v1.2 分段起點，修補漏掉的資格標題及標點斷開的標題。
    by_job=defaultdict(list)
    for row in sentences:
        by_job[row['ref']].append(row)
    index={}
    for ref,doc in by_job.items():
        doc.sort(key=lambda s:s['sentence_id'])
        sec='TEXT'
        header=''
        anchor=''
        previous=None
        block=0
        for i,s in enumerate(doc):
            t=s['text']
            clean=t.strip('【】[]#＊*•▍- ：:?？·+')
            new=None
            if s['section_id'] and previous!=s['section_id']:
                new=s['section']
            for label in ('required','preferred','task'):
                if match('heading_'+label,clean):
                    new=label.upper()
            if re.fullmatch(r'About (?!you$|the role$|this role$|your role$).{2,30}|公司介紹|關於我們|Our company|Compensation.*',clean,re.I):
                new='COMPANY'
            if not new and re.fullmatch(r'【[^】]{1,36}】',t):
                new='PREFERRED' if match('preferred',t) else 'TEXT'
            if t.startswith('【') and '】' not in t and i+2<len(doc) and doc[i+2]['text']=='】':
                new='TEXT'
                t=''.join(d['text'] for d in doc[i:i+3])
            if new:
                block+=1
                sec,header,anchor=new,t,''
            previous=s['section_id']
            s.update(block=block,role_section=sec,heading=header,anchor=anchor)
            # 陣列前導語保留至下個區段，避免第三個條列項目脫離「例如」或「任一」。
            if re.search(r'例如[：:]$|(?:one of|such as|following)[：:]$|選一組就好|擇一[：:]$',t,re.I):
                anchor=t
            elif anchor and not re.match(r'^[•·・\-】]|^.{1,14}派[：:]|^選一',t) and len(t)>40:
                anchor=''
        for i,s in enumerate(doc):
            prev=doc[i-1]['text'] if i and doc[i-1]['block']==s['block'] else ''
            nxt=doc[i+1]['text'] if i+1<len(doc) and doc[i+1]['block']==s['block'] else ''
            links=[d['text'] for d in doc[max(0,i-3):i+4] if d['block']==s['block'] and d!=s and match('context',d['text'])]
            index[ref,s['sentence_id']]=dict(section=s['role_section'],heading=s['heading'],previous=prev,
                following=nxt,anchor=s['anchor'],linked=links)
    return index

def clause(text,raw):
    # 以明確轉折和分號切開；重複出現於多個分句時保留整句，交由衝突規則處理。
    parts=re.split(r'[;；]|，但|，若|,\s*(?:but|while|however)\s+',text,flags=re.I)
    return next((part for part in parts if raw in part),text) if sum(raw in p for p in parts)==1 else text

def assess(row,siblings,ctx,opposing):
    text=row['evidence']
    raw=row['raw_skill']
    sec=ctx['section']
    local=clause(text,raw)
    multi=len(siblings)>1
    tags=[]
    def flag(code,test):
        if test:
            tags.append(code)
    pref=match('preferred',local)
    req=match('required',local)
    ability=match('ability',local)
    neg=match('negative',local)
    mixed=(pref and req) or (sec=='PREFERRED' and req) or (sec=='REQUIRED' and pref)
    conflicts=bool(opposing)
    example=match('example',local) or match('example',ctx['anchor'])
    disj=bool(re.search(r'或|\bor\b',local,re.I))
    alt=match('alternative',local) or match('alternative',ctx['anchor']) or (disj and multi) or bool(re.search(r'\b(?:Python|Java|Go|R|SQL|React|AWS|Azure|GCP)\s*/\s*(?:Python|Java|Go|R|SQL|React|AWS|Azure|GCP)\b',local,re.I))
    cross=bool(ctx['linked']) or match('context',text) or bool(ctx['anchor'])
    if re.search(r'(?:選一|擇一)',ctx['heading']):
        cross=alt=True
    # 在具體條件下，工作行為只算提及。辨識不出要求時保留不確定性。
    environment=match('environment',local)
    duty=match('task',local)
    growth=bool(re.search(r'累積.{0,55}經驗|有機會(?:接觸|實際)|帶領下學習|到職後|eagerness to grow|opportunity to learn',text,re.I))
    if growth or sec=='COMPANY':
        hint,why='MENTIONED','公司介紹或入職後學習'
    elif pref:
        hint,why='PREFERRED','明示加分'
    elif req:
        hint,why='REQUIRED','明示必要'
    elif sec=='PREFERRED':
        hint,why='PREFERRED','加分段落'
    elif sec=='REQUIRED':
        hint,why='REQUIRED','必要段落'
    elif ability or row['demand_level']=='REQUIRED':
        hint,why='REQUIRED','技能或經驗要求'
    elif environment:
        hint,why='MENTIONED','技術環境敘述'
    elif duty or sec=='TASK':
        hint,why='MENTIONED','工作任務提及'
    else:
        hint,why='MENTIONED','缺乏直接條件'
    if neg:
        hint,why='NOT_REQUIRED','否定待判讀'
    if re.search(r'\b(?:at least|minimum of)\s+(?:two|three|[2-9])\s+of|至少[二兩三2-9](?:項|種|個)',local,re.I):
        logic='AT_LEAST_N'
    elif alt:
        logic='ANY_OF'
    elif example:
        logic='EXAMPLE'
    elif multi and re.search(r'都必須|皆須|全部|both\b.{1,75}\band\b|all of the following',local,re.I):
        logic='ALL_OF'
    elif multi:
        logic='UNKNOWN'
    else:
        logic='INDEPENDENT'
    flag('CONFLICT',conflicts)
    flag('NEGATION',neg)
    flag('ALTERNATIVE',alt)
    flag('CROSS_SENTENCE',cross)
    flag('MIXED',mixed or (match('required',text) and match('preferred',text)) or (local==text and match('preferred',text) and match('ability',text) and multi and sec!='PREFERRED'))
    flag('EXAMPLE',example and sec!='COMPANY')
    flag('IMPLICIT',hint=='MENTIONED' and not environment and sec!='COMPANY' and (row['skill_type']=='CAPABILITY' or (duty and sec=='TEXT')))
    flag('AMBIGUOUS',row['confidence_level']=='MEDIUM' or raw.lower() in {'r','go','c','shell','oracle','react','rest','spring','spark','excel','word','ts','js'} or (disj and not multi))
    flag('SHARED_VERB',multi and (duty or ability) and (len(siblings)>=3 or row['skill_type']=='CAPABILITY') and not environment)
    flag('UNKNOWN_SECTION',sec=='TEXT')
    score=min(100,sum(CFG['weights'][r][0] for r in tags))
    # 缺證據及純標題不臆測。明顯公司名誤配直接排除，不納入正向技能統計。
    manual=''
    if not raw.strip() or raw not in text:
        manual='技能原詞與文字不符'
    elif re.fullmatch(r'【[^】]+】|.{1,26}(?:engineer|工程師)|.{1,16}\(DBA\)[:：]',text,re.I):
        manual='只有標題或職稱，無法判定需求'
    elif len(text.strip(' •·-'))<12 and sec=='TEXT' and why=='缺乏直接條件' and not cross:
        manual='短片段缺少條件語境'
    if row['skill']=='Shell' and re.search(r'\bShell Oil\b',text):
        hint,why='EXCLUDED','公司名稱誤配'
    return dict(risk=score,reasons=tags,proposed=hint,basis=why,logic_hint=logic,manual=manual)

def decide(a,threshold):
    if a['manual']:
        return 'HUMAN_REVIEW',a['manual']
    if a['proposed']=='EXCLUDED':
        return 'RULE_DIRECT',a['basis']
    if set(a['reasons']).intersection(CFG['always_gpu']):
        return 'LLM_REQUIRED','高風險條件優先'
    # 將範例誤列為必備或加分，會扭曲後續排名。三個門檻都不可放行。
    if 'EXAMPLE' in a['reasons'] and a['proposed'] in ('REQUIRED','PREFERRED'):
        return 'LLM_REQUIRED','舉例範圍待查'
    if a['basis']=='缺乏直接條件':
        return 'LLM_REQUIRED','需要完整語境'
    if a['risk']>=threshold:
        return 'LLM_REQUIRED','達到策略門檻'
    return 'RULE_DIRECT',a['basis']

def versioned_key(payload):
    # 僅納入實際模型輸入與版本。跨職缺相同語境可重用，職缺和句號保存在對照表。
    return digest(dict(payload=payload,model=CFG['model_version'],prompt=CFG['prompt_version'],
        dictionary=CFG['dictionary'],prompt_hash=PROMPT_HASH,dictionary_hash=DICT_HASH))
PROMPT_HASH=digest((BASE/'config/prompt.txt').read_text())
DICT_HASH=digest(read('inputs/hard_skills.json'))
