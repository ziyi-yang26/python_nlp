"""以每筆職缺為分組單位，計算折外表現。參考標註是 AI 輔助標籤，尚待人工確認。"""
import re
import logging
from time import perf_counter
import jieba
import numpy as np
from sklearn.pipeline import FeatureUnion, make_pipeline
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import ComplementNB
from sklearn.metrics import classification_report,confusion_matrix
from .sample_data import CONFIG,load_json

jieba.setLogLevel(logging.ERROR)

def tokenize(text):
    return [s for s in jieba.lcut(text) if s.strip()]

def model(task):
    # 每折重新學習詞彙與 IDF，字元特徵補足中英混排及技術名詞。
    features=[
        ('word',TfidfVectorizer(tokenizer=tokenize,token_pattern=None,ngram_range=(1,2),max_features=18000)),
        ('char',TfidfVectorizer(analyzer='char',ngram_range=(2,4),max_features=22000))]
    if task=='role':
        # 將短職稱獨立正規化，避免被長篇的公司介紹稀釋。
        features.append(('title',TfidfVectorizer(analyzer='char',ngram_range=(2,5),
                          preprocessor=lambda s:s.split('\n',1)[0].casefold())))
    return make_pipeline(FeatureUnion(features),ComplementNB(alpha=1.0))

def grouping(jobs):
    # 先以公司歸組，再合併高度相似的範本。僅在這 100 筆實驗做兩兩比較。
    groups={}
    shingles={}
    for r in jobs:
        key=r['job_uid']
        words=re.sub(r'\s+','',r['clean'].casefold())
        items={words[i:i+8] for i in range(len(words)-7)}
        company=(r['platform'],r['company'])
        links={groups[k] for k,(co,other) in shingles.items()
               if (co==company and company[1]) or len(items & other)>=.65*len(items | other)}
        groups[key]=key
        for k in groups:
            if groups[k] in links:
                groups[k]=key
        shingles[key]=(company,items)
    return groups

def run(jobs,sents,labels):
    groups=grouping(jobs)
    by_id={r['job_uid']:r for r in jobs}
    role=[]
    demand=[]
    for r in jobs:
        uid=r['job_uid']
        # 移除公司福利，保留職稱及工作內容。抽樣層與說明文字皆未進入特徵。
        text=' '.join(s['text'] for s in sents[uid] if s['section']!='IGNORE')
        role.append((uid,'',r['title']+'\n'+text[:2100],str(labels[uid]['category_id']),str(r['stratum'])))
    from .extract import level
    for a in load_json(CONFIG/'silver_demand.json'):
        if a['label']=='EXCLUDED':
            continue
        uid=a['job_uid']
        s=next(x for x in sents[uid] if x['text']==a['evidence'])
        # 只使用目標技能及原句，不把規則推定的段落類別放進模型。
        demand.append((uid,a['skill'],a['skill']+' '+a['evidence'],a['label'],level(s['section'],s['text'])))
    metrics=[]
    predictions=[]
    for task,rows in [('role',role),('demand',demand)]:
        x=np.array([r[2] for r in rows])
        y=np.array([r[3] for r in rows])
        group=np.array([groups[r[0]] for r in rows])
        classes=sorted(set(y),key=int) if task=='role' else ['REQUIRED','PREFERRED','MENTIONED']
        # 挑選涵蓋所有訓練類別的第一組切割，不使用模型分數選切割。
        for seed in range(42,142):
            folds=list(StratifiedGroupKFold(3,shuffle=True,random_state=seed).split(x,y,group))
            if all(set(y[tr])==set(classes) for tr,_ in folds):
                break
        else:
            raise ValueError('類別過少，無法分組交叉驗證')
        yhat=np.empty(len(y),dtype=object)
        start=perf_counter()
        for n,(tr,te) in enumerate(folds,1):
            assert not set(group[tr]) & set(group[te])
            yhat[te]=model(task).fit(x[tr],y[tr]).predict(x[te])
            for i in te:
                uid,skill,txt,lab,rule=rows[i]
                predictions.append(dict(task=task,job_uid=uid,ref=by_id[uid]['ref'],fold=n,
                                        group=group[i],skill=skill,reference=lab,rule=rule,nb=yhat[i]))
        elapsed=perf_counter()-start
        for name,pred in [('RULE',[t[-1] for t in rows]),('NB',yhat.tolist())]:
            report=classification_report(y,pred,labels=classes,output_dict=True,zero_division=0)
            metrics.append(dict(task=task,method=name,n=len(y),fold_seed=seed,
                                seconds=elapsed if name=='NB' else None,classes=classes,report=report,
                                matrix=confusion_matrix(y,pred,labels=classes).tolist()))
    return metrics,predictions
