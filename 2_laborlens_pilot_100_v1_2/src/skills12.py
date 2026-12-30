"""處理三種技能來源。僅正文與 104 技能欄可進入主統計，職稱另供複核。"""
from .sample_data import CONFIG,load_json
import json,re,unicodedata

SKILLS=load_json(CONFIG/'hard_skills.json')
# 大小寫與全半形正規化只用於結構欄位，保留正文原字串和索引。
def norm(s):
    return ' '.join(unicodedata.normalize('NFKC',s).casefold().split())

lookup={}
contexts={}
negatives={}
for a in SKILLS:
    for word in [a['name'],*a['aliases_zh'],*a['aliases_en']]:
        key=norm(word)
        if key in lookup and lookup[key]!=a:
            raise ValueError(f'別名衝突 {word}')
        lookup[key]=a
    if a['context']:
        contexts[a['name']]=re.compile(a['context'],re.I)
    if a['negative_pattern']:
        negatives[a['name']]=re.compile(a['negative_pattern'],re.I)
# 新增的能力不應吞掉舊技術詞，例如「建立 AI 模型」可與其他工具在同一句出現。
def compile_terms(items):
    return re.compile(r'(?<![a-z0-9_])(?:'+'|'.join(
        f"(?P<s{i}>{a['pattern']})" for i,a in sorted(items,key=lambda pair:-len(pair[1]['name'])))+r')(?![a-z0-9_])',re.I)
tools=compile_terms([(i,a) for i,a in enumerate(SKILLS) if a['level']<4])
abilities=compile_terms([(i,a) for i,a in enumerate(SKILLS) if a['level']==4])

def detect(t):
    for pattern in [tools,abilities]:
        for hit in pattern.finditer(t):
            # 不把 URL 的網域、協定和路徑當作職缺技能。
            if re.search(r'https?://[^\s]*\Z',t[:hit.start()],re.I) or t[hit.end():].startswith('://'):
                continue
            a=SKILLS[int(hit.lastgroup[1:])]
            name=a['name']
            if name in contexts and not contexts[name].search(t):
                continue
            if name in negatives and negatives[name].search(t):
                continue
            # 裸名詞只接受共用測試動詞的列舉，避免把「抗壓性」推成壓力測試。
            if name.endswith(' Testing') and '測試' not in hit.group() and 'test' not in hit.group().lower():
                if not re.search(r'測試與驗證|驗證.{0,10}模組|測試項目',t[:hit.start()]):
                    continue
            if name=='Database Administration' and hit.group()=='資料庫' and not re.search('管理.{0,36}資料庫',t):
                continue
            if name=='C' and t[hit.end():].startswith(('#','++')):
                continue
            if name=='Go' and hit.group().lower()=='go' and hit.group()!='Go':
                continue
            yield hit,a

def meta(a,source,raw,method,confidence):
    return dict(skill=a['name'],skill_id=a['skill_id'],skill_name_zh=a['zh'],skill_type=a['skill_type'],
                skill_group=a['group'],dictionary_version=a['dictionary_version'],raw_skill=raw,
                skill_source=source,method=method,confidence_level=confidence,pc_code=None)

def supplemental(r):
    """保留 104 原始名稱及技能代碼，待查詞不自動歸類。"""
    hits=[]
    pending=[]
    if r['platform']=='104':
        try:
            items=json.loads(r['pc_skills'] or '[]')
            if not isinstance(items,list):
                raise ValueError
        except (TypeError,ValueError):
            items=[]
            pending.append(dict(raw_skill=str(r['pc_skills']),pc_code=None,reason='格式異常'))
        for obj in items:
            raw=str(obj.get('description') or '') if isinstance(obj,dict) else str(obj)
            code=str(obj.get('code','')) if isinstance(obj,dict) else ''
            value=norm(raw)
            a=lookup.get(value)
            if re.fullmatch(r'windows server 20\d\d',value):
                a=lookup['windows server']
            if not a:
                pending.append(dict(raw_skill=raw,pc_code=code,reason='未建立明確別名或產品不明'))
                continue
            rec=meta(a,'PC_SKILLS',raw,'EXACT_ALIAS','HIGH')
            rec.update(pc_code=code,demand_level='UNSPECIFIED',possible_alternative=False,
                       sentence_id=None,section_id=None,section='PC_SKILLS',evidence=raw,
                       evidence_start=None,evidence_end=None)
            hits.append(rec)
    # 職稱可能只指職能，例如機器學習工程師。不得單靠職稱推定技能要求。
    for m,a in detect(r['title']):
        rec=meta(a,'TITLE',m.group(),'TITLE_HINT','LOW')
        rec.update(demand_level='UNSPECIFIED',possible_alternative=False,sentence_id=None,section_id=None,
                   section='TITLE',evidence=r['title'],evidence_start=0,evidence_end=len(r['title']))
        hits.append(rec)
    return hits,pending

def merge(hits):
    # 同一職缺內以穩定 ID 合併，欄位值不覆蓋正文中明示的要求，所有證據仍分列保留。
    grouped={}
    order={'UNSPECIFIED':0,'MENTIONED':1,'PREFERRED':2,'REQUIRED':3}
    for h in hits:
        if h['skill_source']=='TITLE' or h['demand_level']=='EXCLUDED':
            continue
        grouped.setdefault(h['skill_id'],[]).append(h)
    return [dict(max(group,key=lambda x:order[x['demand_level']]),
                 sources=sorted({x['skill_source'] for x in group}),evidence_count=len(group))
            for group in grouped.values()]
