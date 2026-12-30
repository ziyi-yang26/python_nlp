"""只解讀有證據的 104 欄位。保留多值、空值、代碼來源與無法判定的狀態。"""
import json
from .sample_data import CONFIG, load_json

CODES = load_json(CONFIG / '104_codes.json')
DEGREE_ZH = dict(HIGH_SCHOOL='高中', ASSOCIATE='專科', BACHELOR='大學',
                MASTER='碩士', DOCTORATE='博士', NO_REQUIREMENT='學歷不拘', UNKNOWN='待核對')

def decode_edu(raw):
    # 只有完整六個代碼同時出現，才有「學歷不拘」的公開案例可支持。
    try:
        values = json.loads(raw) if isinstance(raw,str) else raw
    except ValueError:
        return 'UNKNOWN'
    if not isinstance(values,list) or not values or any(type(x) is not int for x in values):
        return 'UNKNOWN'
    allowed = set(values)
    if allowed == set(CODES['unrestricted']):
        return 'NO_REQUIREMENT'
    if any(str(x) not in CODES['optionEdu'] for x in allowed):
        return 'UNKNOWN'
    return CODES['optionEdu'][str(min(allowed))]

def decode(r):
    """禁止把 HF 原始值套用到 104 代碼。0 表示經歷不拘，年數保留空值。"""
    if r['platform'] != '104':
        return None
    period = str(r['period'])
    years = CODES['period'].get(period)
    status = 'NO_REQUIREMENT' if period=='0' else 'MINIMUM' if years is not None else 'UNKNOWN'
    return dict(version=CODES['version'], optionEdu=r['edu'], period=r['period'],
                remoteWorkType=r['remote_code'], jobRo=r['employment'],
                degree=decode_edu(r['edu']), period_status=status, years=years,
                remote_hint=CODES['remoteWorkType'].get(str(r['remote_code']),'UNKNOWN'),
                hours_hint=CODES['jobRo'].get(str(r['employment']),'UNKNOWN'))

def review_codes(r, codes, q, w):
    # 僅作檢核，子技能年資、替代資格不自動覆蓋職缺整體門檻。
    import re
    notes=[]
    if codes['degree']=='UNKNOWN' or codes['period_status']=='UNKNOWN':
        notes.append('學歷或年資代碼待核')
    if codes['hours_hint']=='UNKNOWN':
        notes.append('職務性質代碼待核')
    if str(codes['remoteWorkType']) not in CODES['remoteWorkType']:
        notes.append('遠端代碼待核')
    if codes['hours_hint']=='FULL_TIME' and re.search('兼職|工讀',r['title']):
        notes.append('職稱提及兼職或工讀，代碼推定全職')
    if q:
        years=[v for v in q['experience'] if v['basis']=='TEXT']
        limits=[v['minimum'] for v in years if v['kind']=='RELATED']
        if limits and codes['period_status']!='UNKNOWN' and max(limits)!=codes['years']:
            notes.append('內文年資與結構欄位不同，核對適用範圍')
        if any(v['kind']=='ALTERNATIVE' for v in years):
            notes.append('工作經驗可作替代資格，核對適用範圍')
    if w and codes['remote_hint'] not in ('UNKNOWN',w['work_mode']):
        notes.append('遠端代碼與文字不一致')
    return notes
