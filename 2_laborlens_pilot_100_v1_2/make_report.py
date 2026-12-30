"""依本次凍結的 100 筆結果繪製報告。換樣本時需重寫文字解讀。"""
import os,json
from collections import Counter
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor as color
base=Path(__file__).resolve().parent
out=base/'reports'
out.mkdir(exist_ok=True)
read=lambda p:json.loads((base/p).read_text())
jobs=[json.loads(s) for s in (base/'results/json/job_analysis.jsonl').read_text().splitlines()]
use=[j for j in jobs if j['status']=='COMPLETED']
cats=read('config/job_categories.json')
metrics=read('results/metrics.json')
assert len(use)==89 and metrics[3]['matrix'][1]==[18,0,2], '本報告只適用本次樣本'
pdfmetrics.registerFont(TTFont('J',os.environ.get('REPORT_FONT','/Users/ziyi/Library/Fonts/微軟正黑體-1.ttf')))
c=Canvas(str(out/'職缺分析_100筆.pdf'),pagesize=(600,810))
c.setTitle('職缺分析｜100 筆試作與四個主題')
ink='#142E48';gray='#486379';teal='#00776F';blue='#315C9B';gold='#B66618';bg='#F0F5F8'
def box(x,y,w,h,col=bg):
    c.setFillColor(color(col));c.rect(x,810-y-h,w,h,fill=1,stroke=0)
def t(x,y,s,size=10,col=ink,right=False):
    s=str(s)
    c.setFont('J',size);c.setFillColor(color(col))
    assert x+(0 if right else pdfmetrics.stringWidth(s,'J',size))<=590,(x,s)
    (c.drawRightString if right else c.drawString)(x,810-y,s)
def start(n,tag,title,sub):
    box(0,0,600,6,teal)
    t(34,37,'LABORLENS   /   100 JOBS     +     '+tag,10,teal)
    t(565,37,'試作報告     0'+str(n)+'  /  06',10,gray,True)
    t(32,78,title,23);t(34,104,sub,10,gray)
    box(34,762,532,1)
    t(34,783,'104 人力銀行    /    Hugging Face       •       固定分層樣本，資料僅供流程驗證',9,gray)
    t(566,783,'LABORLENS',9,teal,True)
def heading(y,s):
    box(34,y-12,4,14,teal);t(46,y,s,13)
def note(y,lines):
    box(34,y,532,len(lines)*19+17)
    for i,line in enumerate(lines):t(46,y+20+i*19,line,10)
def row(y,values,cols,header=False,alt=False):
    if header or alt:box(34,y-14,532,21,ink if header else bg)
    for i,(s,x) in enumerate(zip(values,cols)):
        t(x,y,s,9.5,'#FFFFFF' if header else ink,i>0)
def counts(key,sub):
    return Counter(i['skill' if key=='hard_skills' else 'soft_skill'] for j in sub for i in j[key])
# 跨來源比較及熱力圖僅使用正文。合併口徑見第六頁。
combined=use
use=[dict(j,hard_skills=[s for s in j['hard_skills'] if 'DESCRIPTION' in s['sources']]) for j in use]
top=counts('hard_skills',use).most_common(20)
soft=counts('soft_skills',use).most_common()
start(1,'OVERVIEW','100 筆職缺，89 筆納入四主題分析','以職稱分層抽取兩個來源各 50 筆，再依主要工作職責判定職類。全程保留原文與職缺識別碼。')
for i,(s,a,b) in enumerate([('目標職類','89','104 有 44 筆，HF 有 45 筆'),('範圍外','11','非 IT 5 筆、其他 IT 6 筆'),('待複核','28','含範圍外，原因可重疊')]):
    x=34+i*180;box(x,129,172,88,bg);t(x+11,149,s,10,gray);t(x+11,178,a,22,teal);t(x+11,201,b,9)
heading(248,'四個主題的觀察')
for i,(a,b,d) in enumerate([
('01   硬實力','Python 在 33 筆描述出現，合併技能欄後有 42 筆。','其中 23 筆列入必要條件，有 12 筆可能允許其他技術替代。'),
('02   資格條件','61 筆有最低年資數值，中位數為 3 年。','最低學歷為學士者 28 筆，35 筆學歷不明。9 筆可辨識到證照名稱。'),
('03   軟實力','團隊合作出現於 61 筆，高於問題解決 38 筆及溝通 37 筆。','英文職缺篇幅較長，較容易觸發行為詞，來源差異需要另外驗證。'),
('04   工作型態','全遠端與混合辦公各 13 筆，明確到班 6 筆，另 57 筆未知。','未知占 64.0%，若直接當成到班，會把到班筆數從 6 筆放大到 63 筆。')]):
    y=281+69*i;t(34,y,a,11,teal);t(148,y,b,11);t(148,y+20,d,9.5,gray);box(34,y+37,532,1)
heading(563,'本次判讀的限制')
note(581,['職稱規則命中的職缺才會入選。第 1 至 15 類各來源先抽 3 筆，未按市場比例加權。',
'職責判讀讓 6 筆改類。第 16、17 類保留分類紀錄，沒有列入以下主題的分母。',
'職業與技能句的參考標註由 AI 輔助建立。結果尚未由兩位組員獨立標註及裁決。',
'這次執行本機規則與 TF-IDF 基準模型。未執行 Qwen3、模型微調或叢集作業。'])
t(34,709,'建議先複核這 28 筆，同步建立獨立測試集，再決定要將哪些句子送入模型。',11,teal)
c.showPage()
start(2,'HARD SKILLS','硬實力｜提到一項技能，代表必須會嗎？','同職缺、同技能只保留一筆。只計工作描述，分母為 89 筆。長條總長代表提及職缺數。')
cols=[40,360,408,458,504,559]
row(143,['技能     /     前 20 名','必要','加分','僅提及','合計','提及率'],cols,True)
for n,(name,num) in enumerate(top):
    y=169+n*23
    arr=Counter(i['demand_level'] for j in use for i in j['hard_skills'] if i['skill']==name)
    vals=[arr[k] for k in ('REQUIRED','PREFERRED','MENTIONED')]
    row(y,[name,*vals,num,f'{num/89:.1%}'],cols,alt=n%2)
    x=148
    for value,col in zip(vals,[teal,'#E2A140','#8DAAC7']):
        box(x,y-8,value*4.9,8,col);x+=value*4.9
for i,(s,col) in enumerate(zip(['必要 382','加分 133','僅提及 273'],[teal,'#E2A140','#8DAAC7'])):
    box(40+i*117,631,10,10,col);t(57+117*i,640,s)
t(557,640,'正文合計 788 組',10,gray,True)
note(666,['例：Python 在 104 樣本中有 8 / 44 筆，HF 有 25 / 45 筆。多項技能可同時出現。',
'必要條件內的「A 或 B」會同時標記兩項，另設 possible_alternative 供檢查。',
'技能名稱透過字典正規化。API 與 REST API 等上下位概念仍可能同時命中。'])
c.showPage()
start(3,'QUALIFICATIONS & WORK','資格條件與工作型態｜分開看兩個來源','職缺未寫明、欄位無法解讀時留為未知。資料來源和語言同時改變，不能用這批資料推論國別差異。')
cols=[42,305,389,476,555]
heading(139,'最低學歷、科系與年資')
row(169,['指標','104  /  44','HF  /  45','合計','占 89 筆'],cols,True)
for i,(s,a,b) in enumerate([('學歷不限',2,0),('高中',5,0),('專科',16,0),('學士',18,10),('碩士',3,0),('學歷未知',0,35),('可辨識科系',18,13),('可辨識證照',2,7),('有最低年資數值',30,31)]):
    row(193+i*22,[s,a,b,a+b,f'{(a+b)/89:.1%}'],cols,alt=i%2)
note(392,['有年資數值者的最低年資中位數為 104 的 3 年、HF 的 5 年。另 14 筆不拘、14 筆未知。',
'104 的 17 個公開案例支持年資及學歷對照。詳見試算表「104 公開案例」，仍需核對例外。'])
heading(480,'工作地點安排與聘僱類型')
row(509,['工作安排','104  /  44','HF  /  45','合計','占 89 筆'],cols,True)
for i,(s,a,b) in enumerate([('全遠端',2,11),('混合辦公',3,10),('明確到班',3,3),('未知',36,21)]):
    row(534+i*23,[s,a,b,a+b,f'{(a+b)/89:.1%}'],cols,alt=i%2)
note(637,['聘僱類型另計。全職 64 筆、合約 1 筆、實習 1 筆、未知 23 筆。',
'工作安排以職缺條款優先。例 J062 的欄位標示可遠端，但內文要求進辦公室，判為混合。',
'7 筆遠端欄位與文字衝突，已列入複核清單。remote=False 本身不足以判定到班。'])
c.showPage()
start(4,'SKILLS BY ROLE','軟實力｜團隊合作最常出現','格內數字代表出現技能的職缺數，底色深淺依該職類的比例。每類僅 4 至 8 筆，適合找案例複核。')
def heat(y,key,names,head):
    box(34,y-15,532,21,ink);t(40,y,'職類',9,'#FFFFFF');t(195,y,'筆數',9,'#FFFFFF',True)
    for i,h in enumerate(head):t(228+46*i,y,h,8,'#FFFFFF',True)
    for i,cat in enumerate(cats[:15]):
        yy=y+20+15*i
        group=[j for j in use if j['classification']['category_id']==i+1]
        hist=counts(key,group);t(40,yy,cat['name'],8.4);t(193,yy,len(group),8.5,gray,True)
        for k,name in enumerate(names):
            a=hist[name];z=round(4*a/len(group));x=200+46*k
            box(x,yy-11,44,14,[bg,'#C6E7E4','#82C5BC','#257E79','#065651'][z])
            t(x+24,yy,a,8,'#FFFFFF' if z>=3 else ink,True)
heading(136,'軟實力前八項')
heat(163,'soft_skills',[s for s,v in soft[:8]],['合作','解題','溝通','責任','領導','學習','細心','創新' if soft[7][0].startswith('Creat') else '適應'])
heading(436,'同一批職缺的硬實力前八項（只計描述）')
heat(463,'hard_skills',[s for s,v in top[:8]],[{'Kubernetes':'K8s'}.get(s,s) for s,v in top[:8]])
t(34,735,'軟實力共 13 類、186 組職缺與能力配對。同一職缺可同時出現多項，完整證據請見試算表。',9.5,gray)
c.showPage()
start(5,'EVALUATION','基準模型｜加分條件是主要盲點','職類以職缺為單位，需求程度以技能與原句為單位。依公司及相似文本分組，Naive Bayes 採三折驗證。')
cols=[42,312,394,477,557]
row(145,['任務與方法','樣本','Accuracy','Macro F1','正確數'],cols,True)
for i,m in enumerate(metrics):
    p=m['report']
    row(171+23*i,[('職類' if i<2 else '需求')+('  /  規則' if i%2==0 else '  /  TF-IDF + ComplementNB'),m['n'],f"{p['accuracy']:.1%}",f"{p['macro avg']['f1-score']:.3f}",sum(r[k] for k,r in enumerate(m['matrix']))],cols,alt=i%2)
t(34,271,'Accuracy 為整體答對率。Macro F1 將各類的精確率與召回率調和後等權平均，反映小類別表現。',9.5,gray)
heading(309,'技能需求混淆矩陣  /  Naive Bayes')
cols=[42,310,395,478,555]
row(339,['參考標註 ↓    預測 →','必要','加分','僅提及','合計'],cols,True)
for i,arr in enumerate(metrics[3]['matrix']):
    row(363+22*i,[['必要','加分','僅提及'][i],*arr,sum(arr)],cols,alt=i%2)
note(430,['20 筆加分條件全部判錯，其中 18 筆被判為必要。建議加入段落標題、前句及替代條件。',
'抽樣沿用職稱規則，規則也曾依樣本調整，分數可能偏高。這組比較只用於找問題。'])
heading(518,'抽查、運算與下一步')
for i,line in enumerate(['12 筆 AI 輔助抽查中，13 類軟實力的 Micro F1 為 0.857、Macro F1 為 0.448。少見類別',
'常沒有正例，計分時無法定義的 F1 設為 0。應補標少見類別，並檢查未命中的原文。',
'89 筆共 3,028 句，字典篩出 674 句。字元數從 244,977 降到 58,967，減少 75.9%。',
'這是輸入文字量的差異，尚未量測 GPU 時間、token 或推論費用。',
'先請兩位組員獨立複核，保留未經調整的測試集。後續再比較規則、基準模型與 Qwen3，',
'同時量測每千筆耗時、漏掉的技能及人工複核量。']):
    t(34,549+21*i+10*(i//2),line,10)
t(34,725,'組員分工建議    /    先查 J029、J037、J046，再查多選技能、遠端衝突與職類分歧。',11,teal)
c.showPage()
start(6,'SKILL DICTIONARY   /   v1.2','七筆原先沒有命中的職缺，都找到了技能','字典由 172 項擴充到 224 項。表內配對指一份職缺中的一種技能，重複提及與跨欄重複皆只計一次。')
cmp=read('results/skill_comparison.json')
cols=[42,290,373,462,557]
row(142,['版本與來源','命中職缺','覆蓋率','配對數','工具或平台職缺'],cols,True)
for i,r in enumerate(cmp['stats'][:3]):
    row(169+i*24,[['v1.1   工作描述','v1.2   工作描述','v1.2   描述與 104 技能欄'][i],r['hits'],f"{r['rate']:.1%}",r['pairs'],r['tool_jobs']],cols,alt=i%2)
note(238,['原先 652 組全部保留，描述增加 136 組。104 技能欄有 156 筆原值，151 筆可明確對應。',
'其中 41 組已在描述出現，110 組只在技能欄出現，標為「未明示」。另有 5 筆留待查核。'])
heading(330,'原先零命中的七筆案例')
cols=[42,155,221,555]
row(362,['編號','描述','合併','可回查的技能例子'],cols,True)
for i,r in enumerate(x for x in cmp['changes'] if not x['before']):
    ex=['需求分析、模型維運；技能欄另有 Python 等七項','資料處理、模型開發與調校','網域服務、權限及備份管理','虛擬機、儲存維運；技能欄另有 Windows Server','第一線技術支援、故障排除、功能測試','測試案例設計、效能測試；技能欄另有 LDAP 等四項','整合測試、相容性測試與問題追蹤'][i].replace('；','。')
    row(388+i*23,[r['ref'],r['description'],r['combined'],ex],cols,alt=i%2)
heading(573,'如何解讀檢查結果')
note(595,['12 筆 104 職缺 × 34 項技能，共 408 個判斷。AI 參考標註包含 57 個正例，舊版命中 9 個，',
'新版命中 57 個。這批案例已用於修訂規則與校對標註，不能用來估計新資料的準確率。',
'候選句由 571 句增加到 674 句。比較來源時只用描述，安排複核時可參考完整技能欄。',
'下一步先核對 C++.Net、Apple、Cloud、Oracle 與 Copilot，再由組員獨立標註新樣本。'])
t(34,728,'完整差異見試算表的「技能版本比較」、「逐筆技能變化」及「技能證據」。',10,teal)
c.save()
