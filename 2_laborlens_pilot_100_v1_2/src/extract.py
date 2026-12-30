"""以可追溯的段落與原文證據進行四項分析。索引為清洗後文字的 Python 字元位置。"""
import re
import json
from nltk.tokenize import PunktTokenizer
from .sample_data import CONFIG, load_json

EN = PunktTokenizer('english')
from .skills12 import detect,meta,merge,supplemental
# 保持 v1.1 的段落辨識邏輯，避免擴詞意外改寫既有軟實力及資格判讀。
from .sample_data import BASE
SKILLS = load_json(BASE/'baseline/dictionary_v1_1.json')
SOFT = load_json(CONFIG/'soft_skills.json')
# 長詞優先，保留 C++、C#、.NET。英數邊界允許中英文相連。
TECH = re.compile(r'(?<![a-z0-9_])(?:' + '|'.join(
    f"(?P<s{i}>{s['pattern']})" for i,s in sorted(enumerate(SKILLS),key=lambda x:-len(x[1]['name']))
) + r')(?![a-z0-9_])',re.I)
PREF = r'加分|尤佳|為佳|優先考慮|優先錄取|者佳|is a plus|preferred|nice.to.have|desirable|bonus|a plus\b|stand out|would be a plus'
MUST = r'熟悉|精通|具備|具.+經驗|必須|必要|擅長|熟練|需有|至少|必備|需具|^熟|proficien|expertise (?:in|with)|experience (?:in|using|with|working)|must have|is required|strong knowledge|hands.on experience'
SECTIONS = [
    ('PREFERRED',r'加分|nice.to.have|preferred|bonus|what sets you apart|desired|stand out|pluses'),
    ('REQUIRED',r'必要|應徵條件|專長與技能|資格條件|任職資格|必備|技能需求|職務需求|工作條件|條件要求|專業需求|requirements?|qualifications?|hard skills|must.have|required skills|what you.{0,8}(?:bring|need)|you may be a good fit|who you are|^you$|what sets you up'),
    ('IGNORE',r'公司福利|福利制度|薪資福利|benefits|what we offer|we offer|why you.ll love|compensation|equal opportunity|perks'),
    ('TASK',r'工作內容|職務內容|職務說明|主要職責|工作職責|職務目標|responsibilities|what you.{0,8}(?:do|own|work on)|your mission|what will you do|the role|about the role|工作項目|what you will be doing|what you will do|how you.ll make'),
]
def level(section,text):
    if re.search(r'not (?:a )?(?:mandatory|required|necessary)|不要求|無須具備',text,re.I) and not re.search(PREF,text,re.I):
        return 'EXCLUDED'
    if re.search(PREF,text,re.I) or section=='PREFERRED':
        return 'PREFERRED'
    if section=='REQUIRED' or re.search(MUST,text,re.I):
        return 'REQUIRED'
    return 'MENTIONED'

def split(r):
    section='TEXT'
    paragraph=0
    result=[]
    for line in re.finditer(r'[^\n]+',r['clean']):
        txt=line.group()
        if re.match(r'^(?:About MongoDB|About the company|Equal employment opportunity|MKS2 Technologies, LLC, an award-winning)',txt,re.I):
            section='IGNORE'
            paragraph+=1
        # 短標題決定後續句子的語境，避免整篇落在同一區段。
        if len(txt)<63 and not re.search(r'[。.]$',txt) and (len(txt)<25 or not re.search(r'[,，]',txt)) and not TECH.search(txt):
            for name,pattern in SECTIONS:
                if re.search(pattern,txt,re.I) and (len(txt)<39 or ':' in txt or '?' in txt):
                    section=name
                    paragraph+=1
                    break
        spans=EN.span_tokenize(txt) if r['platform']=='HF' else (
            m.span() for m in re.finditer(r'[^。！？；]+[。！？；]?',txt))
        for a,b in spans:
            text=txt[a:b]
            if not text.strip():
                continue
            start=line.start()+a
            result.append(dict(job_uid=r['job_uid'],ref=r['ref'],sentence_id=len(result)+1,
                               section_id=paragraph,section=section,text=text,start=start,end=start+len(text)))
    return result

def evidence(s):
    return dict(sentence_id=s['sentence_id'],section_id=s['section_id'],section=s['section'],
                evidence=s['text'],evidence_start=s['start'],evidence_end=s['end'])

def skills(sentences,r):
    """完整保存命中記錄，另選出每職缺每技能最具體的需求。"""
    all_hits=[]
    soft={}
    for s in sentences:
        t=s['text']
        if s['section']=='IGNORE' or re.search(r'equal opportunity employer|without regard to|salary range|applicants for employment',t,re.I):
            continue
        for hit,item in detect(t):
            if (item['name']=='Excel' and hit.group()=='excel' or
                item['name']=='TypeScript' and 'TS/SCI' in t or
                item['name']=='SAP' and 'joined SAP' in t or
                item['name']=='Elasticsearch' and 'Elasticsearch develops' in t or
                item['name']=='MongoDB' and re.search(r"MongoDB['’]s|at MongoDB|our MongoDB team",t)):
                continue
            if hit.group().lower()!='go' or hit.group()=='Go':
                # 只看同一小句，降低不同技能的「加分」或「必要」相互污染。
                left=re.split(r';|；|，但|, while |, but ',t[:hit.start()])[-1]
                right=re.split(r';|；|，但|, while |, but ',t[hit.end():])[0]
                tag=level(s['section'],left+hit.group()+right)
                if re.search(r'strong plus|also welcome',t,re.I):
                    tag='PREFERRED'
                if re.search(r'we have research papers accepted|^Tech Stack|^Infrastructure / Tools',t,re.I):
                    tag='MENTIONED'
                if tag=='MENTIONED' and re.search(r'深厚專業知識|能設計並開發|熟(?:PL/SQL|Oracle)|experienced with|working knowledge|familiarity with|hands.on experience',t,re.I):
                    tag='REQUIRED'
                # 需求可接受多種工具時，保留條件，避免把每項都解讀為單獨必備。
                alternative=bool(re.search(r'任一|至少一|其中一|擇一|或|\bor\b|such as|e\.g\.|one of|例如|如[： (（]',t,re.I))
                # 信心僅指辨識依據，並非模型機率。列舉與語境比對交給複核表追蹤。
                contextual=item['requires_context'] or item['level']==4
                rec=meta(item,'DESCRIPTION',hit.group(),'CONTEXT_RULE' if contextual else 'REGEX',
                         'MEDIUM' if contextual else 'HIGH')
                rec.update(demand_level=tag,possible_alternative=alternative,**evidence(s))
                all_hits.append(rec)
        for item in SOFT:
            name=item['name']
            for mode in ('explicit','implicit'):
                if re.search(item[mode],t,re.I):
                    if name not in soft or (mode=='explicit' and soft[name]['evidence_type']=='IMPLICIT'):
                        soft[name]=dict(soft_skill_id=item['id'],soft_skill=name,
                                        evidence_type=mode.upper(),**evidence(s))
                    break
    extra,pending=supplemental(r)
    all_hits.extend(extra)
    return merge(all_hits),list(soft.values()),all_hits,pending

def seniority(title):
    for label,pat in [('INTERN',r'實習|\bintern'),('ENTRY','new grad|應屆'),
                      ('LEAD',r'\blead\b|組長'),('SENIOR',r'資深|高級|\b(?:staff|principal|senior|sr)\b'),
                      ('MID',r'\bmid\b'),('JUNIOR',r'\bjunior\b|初階')]:
        if re.search(pat,title,re.I):
            return label
    return 'UNKNOWN'

YEAR=re.compile(r'(?<![\d+–-])(?:\()?(\d{1,2})\)?\s*(?:[-–~至]\s*(\d{1,2}))?(\+)?\s*(?:years?\b|yrs?\b|年)',re.I)
CERT=re.compile(r'AWS Certified Solutions Architect|AWS Certified DevOps Engineer|AWS Solutions Architect|Azure Administrator|Azure Solutions Architect|Professional Cloud Architect|Professional Cloud DevOps Engineer|Professional Cloud Security Engineer|Security\+|Cloud\+|\b(?:CISSP|CRISC|CISA|CCNA|CCNP|CKA|CKAD|GSEC|SSCP|RHCE|PMP|ITIL)\b',re.I)
def qualifications(r, sentences, codes):
    majors=json.loads(r['major'] or '[]')
    certs={}
    edu='UNKNOWN'
    edu_text=''
    years=[]
    # 解碼使用核對過的白名單。無數值的「不拘」另存狀態，不參與中位數。
    if codes and codes['degree']!='UNKNOWN':
        edu=codes['degree']
        edu_text='optionEdu='+r['edu']
    if codes and codes['period_status']=='MINIMUM':
        years.append(dict(minimum=codes['years'], maximum=None,kind='RELATED',basis='CODE_104',
                          evidence='period='+str(r['period'])))
    for s in sentences:
        text=s['text']
        if re.search(r'\bbachelor|\bmaster[’\']?s degree|\bdegree in|大學以上|碩士以上|科系畢業',text,re.I):
            if not edu_text and re.search(r'bachelor|大學以上',text,re.I):
                if not re.search(r'desired|substituted|preferred',text,re.I) and s['section']!='PREFERRED':
                    edu='BACHELOR'
                    edu_text=text
            for m in re.findall(r'computer science|data science|software engineering|information technology|statistics|mathematics|math\b|STEM|資訊相關科系',text,re.I):
                majors.append(m.title() if m.lower()!='math' else 'Mathematics')
        for c in CERT.finditer(text):
            certs[c.group().upper()]=dict(name=c.group(),demand_level=level(s['section'],text),**evidence(s))
        for m in YEAR.finditer(text):
            context=text[max(0,m.start()-43):m.end()+80]
            if not re.search(r'experience|經驗|years (?:as |in |managing )|engineering background|years of professional industry',context,re.I):
                continue
            if re.search(r'leave|years of service|years of launching|anniversary',context,re.I):
                continue
            kind='RELATED'
            clause=text[m.end():].split(',')[0]
            if re.search(r'Linux|雲端服務使用|Ruby on Rails|investments or wealth|in a lead role|audit readiness',clause,re.I):
                kind='SPECIFIC'
            if s['section']=='PREFERRED' or 'typically' in context:
                kind='PREFERRED'
            if re.search(r'plus \d+ years.*\bOR\b|substituted|three \(4\)|may substitute|或具備',text,re.I):
                kind='ALTERNATIVE'
            years.append(dict(minimum=int(m[1]),maximum=int(m[2]) if m[2] and not m[3] else None,
                              kind=kind,basis='TEXT',evidence=text))
    main=[y for y in years if y['kind']=='RELATED']
    chosen=max(main,key=lambda y:y['minimum'],default={})
    return dict(minimum_degree=edu,education_evidence=edu_text,majors=sorted(set(majors)),
                certifications=list(certs.values()),experience=years,
                minimum_years=chosen.get('minimum'),maximum_years=chosen.get('maximum'),
                years_status='MINIMUM' if chosen else codes['period_status'] if codes else 'UNKNOWN',
                years_basis=chosen.get('basis','CODE_104' if codes and codes['period_status']=='NO_REQUIREMENT' else 'UNKNOWN'))

def work_mode(r, codes):
    # 不把 remote=False 或 remoteWorkType=0 直接解讀為到班。
    evidence_text=''
    mode='UNKNOWN'
    flags=[]
    fields=[r['title'],r['location'] or '']+r['clean'].splitlines()
    rules=[
      ('HYBRID',r'部分遠端|混合辦公|hybrid (?:work\b|role|mix)|^hybrid \(|\(Hybrid\)|is hybrid from|designated work from home day'),
      ('ON_SITE',r'非遠端工作|需駐點|需大直駐點|^in office in|^on-site in|on-site at Scott|office.based role'),
      ('REMOTE',r'完全遠端|全遠端|100% remotely|^remote(?:\b|$)(?!: If)|(?:location|work arrangement)\s*[:-]\s*remote|#li-remote|or remote within')]
    for label,pat in rules:
        match=next((x for x in fields if re.search(pat,x,re.I)),None)
        if match:
            mode=label
            evidence_text=match
            break
    if re.search(r'Remote, or .*Hybrid',r['location'] or '',re.I):
        mode='REMOTE'
        evidence_text=r['location']
        flags.append('遠端或混合辦公可選，依可全遠端歸類')
    fallback=codes['remote_hint'] if codes else ('REMOTE' if r['remote'] else 'UNKNOWN')
    if mode=='UNKNOWN' and fallback!='UNKNOWN':
        mode=fallback
        evidence_text='remote=True' if r['remote'] else 'remoteWorkType='+str(r['remote_code'])
    if (r['remote'] and mode in ('HYBRID','ON_SITE')) or (r['remote'] is False and mode=='REMOTE'):
        flags.append('遠端欄位與文字不一致')
    if any(re.search(r'potential for hybrid|exceptional cases|provided on-site support|three \(4\)|specialized experience, OR',x,re.I) for x in fields):
        flags.append('查核例外條件、替代資格或工作地點')
    employment=codes['hours_hint'] if codes else {'fulltime':'FULL_TIME','contract':'CONTRACT',
                'internship':'INTERNSHIP','parttime':'PART_TIME'}.get(re.sub(r'[\s_-]','',r['employment'] or '').lower(),'UNKNOWN')
    if re.search(r'\bintern\b|實習',r['title'],re.I):
        employment='INTERNSHIP'
    elif re.search(r'\bcontract\b',r['title'],re.I):
        employment='CONTRACT'
    return dict(work_mode=mode,mode_evidence=evidence_text,employment_type=employment),flags
