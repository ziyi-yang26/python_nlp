"""以固定樣本的實測分流結果繪製三頁報告。更新策略時需同時重審解讀。"""
import os,json
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor as color
root=Path(__file__).resolve().parent
out=root/'reports'
out.mkdir(exist_ok=True)
stats=json.loads((root/'results/summary.json').read_text())
rules=json.loads((root/'config/routing.json').read_text())
b=stats['balanced']
assert [x['requests'] for x in stats.values()]==[454,351,271], '請先更新報告文字'
pdfmetrics.registerFont(TTFont('J',os.environ.get('REPORT_FONT','/Users/ziyi/Library/Fonts/微軟正黑體-1.ttf')))
c=Canvas(str(out/'GPU任務分流比較.pdf'),pagesize=(600,810))
c.setTitle('LaborLens 1.3｜GPU 任務分流比較')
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
    t(34,37,'LABORLENS   /   v1.3   •   100 JOBS     +     '+tag,10,teal)
    t(565,37,'試作報告     0'+str(n)+'  /  03',10,gray,True)
    t(32,78,title,23);t(34,104,sub,10,gray)
    box(34,762,532,1)
    t(34,783,'104 人力銀行    /    Hugging Face       •       固定分層樣本    /    僅執行 CPU 分流',9,gray)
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

def label(k):
    return rules['strategies'][k]['name']
def parts(s):
    return [s[k] for k in ['RULE_DIRECT','LLM_REQUIRED','HUMAN_REVIEW']]
start(1,'ROUTING','674 句中，建議保留 351 句給 GPU','沿用 100 筆職缺，其中 89 筆屬目標職類。以下是候選工作量，Qwen3 尚未啟動。')
for i,(value,name,sub) in enumerate([('320','CPU 直接處理','含 1 句公司名稱誤配排除'),('351','待語意判讀','較全送少 323 次請求'),('3','人工複核','僅有職稱或段落標題')]):
    x=34+180*i
    box(x,126,172,90,bg)
    t(x+11,147,name,10,gray);t(x+11,176,value,24,[teal,blue,gold][i]);t(x+11,203,sub,9)
heading(251,'三種策略的句子分流')
for p,(name,col) in enumerate(zip(['CPU','GPU 候選','人工'],[teal,blue,gold])):
    x=354+p*76;box(x,241,8,8,col);t(x+12,249,name,9)
for i,(k,s) in enumerate(stats.items()):
    y=277+i*43;t(34,y+14,label(k)+'   >= '+str(s['threshold']),10)
    x=115
    for n,col in zip(parts(s['sentence_paths']),[teal,blue,gold]):
        w=376*n/674;box(x,y,w,22,col)
        if w>40:t(x+w/2-10,y+15,n,10,'#FFFFFF')
        x+=w
    t(563,y+15,f"{s['requests']/674:.1%}",11,blue,True)
t(34,410,'右欄為候選比例。每個策略均有 3 句人工複核。混合句只計一次，優先歸入 GPU 候選。',9,gray)
heading(456,'同一份提示與上下文格式下的輸入量')
cols=[42,190,290,370,468,555]
row(486,['策略','候選請求','目標句字元','輸入字元','字元減幅','雙卡分片'],cols,True)
row(510,['全部送出',674,'58,967','669,733','—','—'],cols)
for i,(k,s) in enumerate(stats.items()):
    row(534+24*i,[label(k),s['requests'],f"{s['target_chars']:,}",f"{s['chars']:,}",f"{1-s['chars']/s['baseline_chars']:.1%}",' / '.join(map(str,s['parts']))],cols,alt=i%2==0)
note(612,['平衡版比保守版少送 103 句。若再改為積極版，就要讓 CPU 接手另外 80 句。',
'先複核這 80 句，確認誤判率可接受，再考慮調高門檻。各策略使用相同的優先保護規則。',
'輸入字元計入提示詞、原句、上下文與 JSON 欄位。這個數值不等於 token、費用或執行時間。'])
t(34,728,'先看 Excel「策略差異」和「CPU 抽查」，可直接填寫標註與裁決。',10,teal)
c.showPage()
start(2,'BREAKDOWN','哪些資料需要較多語意判讀？','平衡版涵蓋 86 個有待判讀句子的職缺。同一職缺可能出現多句，各職類的樣本數與篇幅不同。')
heading(143,'104 的待判讀比例較高，HF 的待判讀句數較多')
cols=[41,211,300,384,465,555]
row(175,['來源','候選母數','保守','平衡','積極','平衡占比'],cols,True)
for i,g in enumerate(b['groups'][:2]):
    nums=[st['groups'][i]['paths']['LLM_REQUIRED'] for st in stats.values()]
    row(203+25*i,[g['group'],g['n'],*nums,f"{nums[1]/g['n']:.1%}"],cols,alt=i%2)
heading(275,'依平衡版待判讀句數排序')
cols=[41,330,408,477,555]
row(307,['職類','職缺數','總句數','待判讀','占比'],cols,True)
rank=sorted(b['groups'][2:],key=lambda g:-g['paths']['LLM_REQUIRED'])
for i,g in enumerate(rank):
    n=g['paths']['LLM_REQUIRED'];y=332+21*i
    row(y,[g['group'],g['jobs'],g['n'],n,f"{n/g['n']:.1%}"],cols,alt=i%2)
    box(193,y-7,n*2.24,6,teal)
note(660,['DevOps 的 111 句中，單一職缺 J076 就有 71 句，其中 26 句列為候選。',
'這份排名可用來分配運算資源。每類只有 4 至 8 個職缺，無法代表市場上的職類難度。'])
c.showPage()
start(3,'REVIEW','分流如何判斷，哪些地方仍要查？','以職缺、句序、標準技能分開評分。1,250 條有效描述紀錄合併為 1,181 個任務，最後再依句合併。')
cols=[41,216,316,397,480,555]
row(140,['策略','CPU 技能','待判讀技能','人工技能','混合句','抽查句'],cols,True)
for i,(k,s) in enumerate(stats.items()):
    row(166+24*i,[label(k),*parts(s['skill_paths']),s['mixed'],s['cpu_audit']],cols,alt=i%2)
heading(255,'平衡版的常見風險')
for i,(reason,n) in enumerate(b['reasons'].items()):
    x=35+i//5*273;y=285+i%5*24
    t(x,y,rules['weights'][reason][1],8.7)
    box(x+152,y-7,70*n/149,6,blue)
    t(x+251,y,n,9,gray,True)
t(34,418,'每個原因依句計數，可重疊。風險分數只用於分流。否定、擇一、衝突、混合與跨句等條件優先。',9,gray)
heading(459,'四個可直接回查的例子')
for i,(k,a) in enumerate([('J037  第 13 句','明示熟悉 SQL，CPU 判為必要。'),('J037  第 18 句','Python、JavaScript、Go 擇一，三個技能合成一個請求。'),('J017  第 29 句','原句只有 PostgreSQL。附上前導語「例如」，避免三種資料庫都列為必要。'),('J026  第 1 句','僅有 DevOps Engineer 職稱，交給人工確認是否排除。')]):
    y=488+i*25;t(34,y,k,9.5,teal);t(144,y,a,9.5)
heading(610,'下一步先驗證分流品質')
note(628,['平衡版從 320 句 CPU 結果中分來源抽取 33 句。這批用於抽查，不計入 351 筆 GPU 請求。',
'舊版 AI 標註已用於檢查與修訂規則，不能當作獨立評估。應由兩位組員分別標註與裁決。',
'另查 J058 的「有幫助但非必要」案例。上一版已排除該句，本次維持相同的 674 句分母。'])
c.save()
