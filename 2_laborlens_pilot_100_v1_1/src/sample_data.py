"""從指定的 Parquet 來源抽樣。候選職類只決定抽樣層，與後續參考答案分開。"""
import hashlib
import json
import re
import html
from collections import Counter, defaultdict
from pathlib import Path
from html.parser import HTMLParser

import pyarrow as pa
import pyarrow.parquet as pq

BASE = Path(__file__).resolve().parents[1]
DATA = BASE / 'data'
CONFIG = BASE / 'config'
RESULTS = BASE / 'results'
DEFAULT_SOURCE = Path('/Users/ziyi/bigdata_website/python_nlp')

def save_json(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf8')

def load_json(path):
    return json.loads(path.read_text(encoding='utf8'))

def write_table(path, rows):
    path.parent.mkdir(exist_ok=True, parents=True)
    pq.write_table(pa.Table.from_pylist(rows), path, compression='zstd')

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

class TextReader(HTMLParser):
    """保留條列、標題與段落邊界，捨棄不可見的程式與樣式。"""
    blocks = {'p','br','div','li','h1','h2','h3','h4','h5','h6','tr','ul','ol','section'}
    def __init__(self):
        super().__init__()
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script','style'):
            self.skip += 1
        if tag in self.blocks:
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script','style'):
            self.skip = max(0, self.skip - 1)
        if tag in self.blocks:
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)

def clean(raw):
    # Greenhouse 常有跳脫後的 HTML。只在確實偵測到標籤時解碼。
    value = raw or ''
    for _ in range(2):
        if re.search(r'&(?:amp;)?lt;/?[a-zA-Z]', value):
            value = html.unescape(value)
    parser = TextReader()
    parser.feed(value)
    parser.close()
    value = re.sub('[\u200b\ufeff\u00ad]', '', ''.join(parser.parts))
    return '\n'.join(' '.join(line.split()) for line in value.splitlines() if line.strip())

def tw_jobs(root, stats):
    # 同一天相同 ID 可能重複，保留最新有效資料。這個來源僅有幾千個 ID。
    latest = {}
    for path in sorted((root/'104_unique_data').rglob('*.parquet')):
        for batch in pq.ParquetFile(path).iter_batches(1024):
            for r in batch.to_pylist():
                stats['tw_rows'] += 1
                key = r['jobNo']
                if key and (r['description'] or '').strip():
                    if key not in latest or r['fetched_at'] >= latest[key]['fetched_at']:
                        latest[key] = r
    stats['tw_unique'] = len(latest)
    for key,r in latest.items():
        yield dict(job_uid='104:'+key, platform='104', source='104', title=r['jobName'],
                   company=r['custName'], url=json.loads(r['link'])['job'],location=r['jobAddrNoDesc'],
                   raw=r['description'], snapshot=str(r['fetched_at'].date()),edu=r['optionEdu'],
                   major=r['major'], period=r['period'], remote_code=r['remoteWorkType'],
                   remote=None, employment=str(r['jobRo']), pc_skills=r['pcSkills'])

def hf_jobs(root, stats, pattern):
    folder = root/'1_hugginface_unique_data_have_description'
    # 先讀短欄位，只對可能入選的列解析大型文字，避免整檔轉成 Python 物件。
    for path in sorted(folder.glob('*.parquet')):
        pf = pq.ParquetFile(path)
        stats['hf_rows'] += pf.metadata.num_rows
        for b in pf.iter_batches(2048, columns=['id','source','title','source_slug','date',
                                  'locations','apply_url','description_html','remote','employment_type']):
            for i,title in enumerate(b['title'].to_pylist()):
                if not pattern.search(title or ''):
                    continue
                r = b.slice(i,1).to_pylist()[0]
                yield dict(job_uid='HF:'+r['id'], platform='HF', source=r['source'], title=title,
                           company=r['source_slug'], url=r['apply_url'], location=' / '.join(r['locations'] or []),
                           raw=r['description_html'], snapshot=r['date'], edu=None,major=None,period=None,
                           remote_code=None, remote=r['remote'], employment=r['employment_type'],pc_skills=None)

def sample(root, seed=42, persist=True):
    categories = load_json(CONFIG/'job_categories.json')
    patterns = {c['id']:re.compile(c['pattern'],re.I) for c in categories}
    any_title = re.compile('|'.join(c['pattern'] for c in categories),re.I)
    stats = Counter()
    selected = []
    used = set()
    for source,stream in [('104',tw_jobs(root,stats)), ('HF',hf_jobs(root,stats,any_title))]:
        pools = defaultdict(list)
        for r in stream:
            group = next((k for k,p in patterns.items() if p.search(r['title'])),None)
            if not group:
                continue
            rank = digest(f"{seed}:{r['job_uid']}")
            pool = pools[group]
            if len(pool)>=20 and rank >= pool[-1][0]:
                continue
            content = clean(r['raw'])
            # 優先挑選可閱讀的中英文樣本，避免把其他語言混入兩種斷句實驗。
            if source=='HF' and (len(content)<240 or len(re.findall('[A-Za-z]',content))<0.6*len(content)
                                 or len(re.findall(r'\b(?:the|with|and|your|our|you|to|of)\b',content,re.I))<8):
                continue
            if source=='104' and len(re.findall(r'[\u4e00-\u9fff]',content))<25:
                continue
            r.update(stratum=group, clean=content, description_hash=digest(content),rank=rank)
            pool.append((rank,r))
            pool.sort(key=lambda pair:pair[0])
            del pool[20:]
        extra = []
        start = len(selected)
        for k in range(1,18):
            quota = 2 if (source,k) in [('104',16),('HF',17)] else 3
            for _,r in pools[k]:
                keys = {r['job_uid'],r['url'],r['description_hash']}
                if keys & used:
                    continue
                if quota:
                    selected.append(r)
                    used.update(keys)
                    quota -= 1
                elif k<=15:
                    extra.append(r)
        for r in sorted(extra,key=lambda item:item['rank']):
            if len(selected)-start>=50:
                break
            keys = {r['job_uid'],r['url'],r['description_hash']}
            if not keys & used:
                selected.append(r)
                used.update(keys)
        if len(selected)-start!=50:
            raise ValueError(f'{source} 合格資料不足 50 筆')
    for i,r in enumerate(selected,1):
        r['ref']=f'J{i:03}'
    if persist:
        write_table(DATA/'sampled_100.parquet',selected)
        save_json(DATA/'source_counts.json',dict(stats))
    return selected

if __name__=='__main__':
    for r in sample(DEFAULT_SOURCE):
        print(r['ref'], r['stratum'],r['title'][:55])
