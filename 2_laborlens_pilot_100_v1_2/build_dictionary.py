"""由 v1.1 的固定字典建立 v1.2。編輯本檔時只在尾端加新 ID，避免重排舊資料。"""
from src.sample_data import BASE, CONFIG, load_json, save_json
import re

# 1 工具與語言，2 平台與系統，3 方法與概念，4 可由具體任務辨認的技術能力。
base=load_json(BASE/'baseline/dictionary_v1_1.json')
platform=set(range(21,36))|set(range(73,91))|{43,44,71,72,98,108,109,116,117,118,119,120,121,123,147}
concept={27,45,46,48,49,50,58,59,60,62,63,64,65,66,67,70,101,102,110,111,112,113,114,115,122,124,141,142,143,144,145,148,149,150,160,161,168,171}
extra_alias={'SQL Server':['MS SQL','MSSQL','MS SQL Server'],'Vue':['VueJS','Vue.js'],'React':['ReactJS','React.js'],
 'GCP':['Google Cloud','Google Cloud Platform'],'Azure':['Microsoft Azure'],'Apache Spark':['Spark'],
 'Machine Learning':['機器學習'],'Deep Learning':['深度學習'],'Unit Testing':['單元測試'],
 'Test Automation':['測試自動化','自動化測試'],'Kubernetes':['K8s'],'PostgreSQL':['Postgres'],'AWS':['Amazon Web Services'],
 'NLP':['自然語言處理','Natural Language Processing'],'Go':['Golang'],'Computer Vision':['機器視覺','電腦視覺']}
# 短代碼和有歧義的英文單字，只接受指定情境。結構欄位另採完整名稱匹配。
patch={'R':r'(?-i:R)(?=[,，、/)]|\s+programming|語言)','AWS':r'AWS|Amazon Web Services?',
 'Windows Server':r'Windows Server(?:\s+20\d\d)?','REST API':r'RESTful(?: APIs?)?|REST APIs?|(?-i:REST)',
 'Go':r'Golang|(?-i:Go)(?=[,，、/)]|\s+programming|語言|\s*擇一)',
 'Oracle DB':r'Oracle(?: Database| DB)?(?! Cloud)','Scikit-learn':r'scikit[- ]learn|sklearn'}
negative={'TypeScript':r'\bTS/SCI\b','GitHub':r'GitHub stars','SaaS':r'size of SaaS|我們是一個專注於','Excel':r'(?-i:\bexcel\b) (?:at|in|if|with|as|when|by)',
 'MongoDB':r"MongoDB['’]s|at MongoDB|our MongoDB team",'SAP':r'joined SAP','Elasticsearch':'Elasticsearch develops',
 'C':r'(?-i:\bC\b)[- ](?:level|suite|輪)|Series C\b','Spring':r'Spring (?:20\d\d|internship)'}
zh={'Machine Learning':'機器學習','Deep Learning':'深度學習','Data Warehouse':'資料倉儲','Data Lake':'資料湖',
    'Test Automation':'自動化測試','Unit Testing':'單元測試','NLP':'自然語言處理','Computer Vision':'電腦視覺',
    'Generative AI':'生成式人工智慧','LLM':'大型語言模型','Firewall':'防火牆','Microservices':'微服務','統計分析':'統計分析'}
for i,a in enumerate(base,1):
    a.update(level=3 if i in concept else 2 if i in platform else 1,zh=zh.get(a['name'],a['name']),
             aliases=extra_alias.get(a['name'],[]),pattern=patch.get(a['name'],a['pattern']))

def add(level,group,name,cn,pattern=None,aliases=(),context=None):
    base.append(dict(name=name,zh=cn,level=level,group=group,pattern=pattern or re.escape(name),
                     aliases=list(aliases),context=context))

# 專有名詞沿用原名。不因 VM 推論 VMware，也不把 GitHub 當成 GitHub Actions。
for n,g,p in [
 ('GitHub','開發工具',r'GitHub(?!\s+Actions)'),('C','程式語言',r'(?-i:C)(?=語言| programming|/C\+\+|[,、]\s*C\+\+)'),
 ('MATLAB','資料分析',None),('ChatGPT','人工智慧',None),('Spring','開發框架',r'(?-i:Spring)(?= Framework| MVC| Cloud| Security|[,、/])'),
 ('Looker Studio','商業分析',r'Looker Studio|Google Data Studio'),('Google Analytics','商業分析',r'Google Analytics(?! 4)'),
 ('Microsoft Word','辦公工具',r'Microsoft Word|MS Word'),('SSH','維運與網路',None),('LDAP','維運與網路',None),
 ('HTTP','維運與網路',r'HTTPS?(?!://)'),('Socket','維運與網路',r'socket programming|Socket程式設計'),
 ('Firebase','雲端',None),('Android','作業系統',None),('Scrum','開發方法',None),('SaaS','雲端',None),
 ('SEO','商業分析',None),('OOP','開發方法',r'OOP|object.oriented programming|物件導向程式設計')]:
    add(2 if g in ['雲端','作業系統'] and n!='SaaS' else 3 if n in ['LDAP','HTTP','SSH','Socket','SaaS','Scrum','OOP','SEO'] else 1,
        g,n,n,p,{'Microsoft Word':['Word','MS Word'],'Looker Studio':['Google Data Studio']}.get(n,[]))
add(2,'基礎架構','Virtual Machine','虛擬機',r'virtual machines?|(?-i:VM)s?|虛擬機(?:器)?',['VM','虛擬機'])
add(3,'基礎架構','Virtualization','虛擬化',r'virtuali[sz]ation|虛擬(?:化|架構)')
add(3,'基礎架構','Domain Services','網域服務',r'domain services?|網域服務')
add(3,'資料科學','Feature Engineering','特徵工程',r'feature engineering|特徵工程')
add(3,'資料科學','Data Cleaning','資料清洗',r'data clean(?:s?ing|up)|(?:數據|資料)清(?:理|洗)')
# 動作與對象需要一起成立。例如「處理」或「調整」單獨出現時，不推定技術能力。
for name,cn,pat in [
 ('Data Processing','資料處理',r'data processing|process(?:ing)? (?:raw )?data|(?:資料|數據)處理|處理(?:資料|數據)'),
 ('Model Development','模型開發',r'(?:建立|開發|建構)(?:\s*AI\s*)?模型|模型(?:開發|建立)|(?:develop|build|train)(?:ing)? (?:machine learning |ML |AI )?models?|model development'),
 ('Model Optimization','模型調校',r'(?:優化|調整|調校|微調)[^:：，,。]{0,12}模型|模型.{0,4}(?:優化|最佳化|調校|微調)|model (?:optimization|tuning)|fine.tuning (?:of )?(?:AI |ML )?models?'),
 ('Model Operations','模型維運',r'模型(?:系統)?維運|監控模型|model monitoring|monitor(?:ing)? model performance'),
 ('Requirements Analysis','需求分析',r'需求(?:訪談|分析|釐清)|釐清需求|訪談需求|requirements (?:analysis|gathering)')]:
    add(4,'資料與建模' if not name.startswith('Requirements') else '系統分析',name,cn,pat)
for name,cn,pat,context in [
 ('Access Management','權限管理',r'權限(?:或帳號)?(?:管理|調整|控管)|帳號管理|access management|access control',None),
 ('Server Administration','伺服器管理',r'伺服器|server administration|server management|主機維護',r'管理|維運|架設|維護|administration|management'),
 ('Database Administration','資料庫管理',r'資料庫管理|管理資料庫|database administration|database management|資料庫(?=、|，|及|與|等)',r'管理|administration|management'),
 ('Cloud Resource Management','雲端資源管理',r'雲端資源|雲端環境.{0,10}資源管理|cloud resource management|manage cloud resources',r'管理|維運|維護|manage'),
 ('Backup Management','備份管理',r'備份機制|備份管理|backup management|backup and recovery|備份與還原',r'管理|維護|維運|還原|backup'),
 ('Storage Management','儲存維運',r'storage|儲存設備|儲存系統',r'維運|維護|管理|storage (?:administration|management)'),
 ('System Maintenance','系統維護',r'(?:資訊|應用|作業)?系統(?:之)?(?:維護|維運)|維護資訊系統|system maintenance|maintain(?:ing)? IT systems?',None),
 ('Data Center Operations','機房維運',r'機房|data cent(?:er|re) operations',r'維運|維護|管理|operations'),
 ('System Inspection','系統巡檢',r'巡檢|服務檢點|system inspection',r'系統|服務|主機|system'),
 ('L1 Technical Support','第一線技術支援',r'第一線技術支援|L1 (?:technical )?support|level 1 (?:technical )?support',None),
 ('Troubleshooting','技術故障排除',r'(?:故障(?:事件)?|障礙|問題)排除|疑難排解|troubleshoot(?:ing)?',r'系統|網路|網絡|障礙|故障|硬體|軟體|IT\b|技術|設備|伺服器|電腦|主機|Linux|debug|service|network|system|incident|software|infrastructure|application|database|hardware|production|issue|technical')]:
    add(4,'維運與網路',name,cn,pat,context=context)
for name,cn,pat in [
 ('Test Planning','測試規劃',r'test planning|test plans?|測試計[畫劃]|測試規劃'),
 ('Test Case Design','測試案例設計',r'測試案例|test cases?'),
 ('Issue Tracking','問題追蹤',r'issue tracking|bug tracking|問題追蹤|追蹤問題|缺陷追蹤'),
 ('Test Environment Maintenance','測試環境維護',r'維護測試環境|測試環境維護|maintain(?:ing)? test environments?')]:
    add(4,'軟體測試',name,cn,pat,context=r'擬定|建立|撰寫|編寫|設計|design|writ|creat|develop' if name=='Test Case Design' else None)
# 「測試與驗證…功能、相容性、效能」是共用動詞的列舉。只有同一句有測試動作才接受裸名詞。
for name,cn,term in [('Functional','功能','功能性?'),('Integration','整合','整合性?'),('Compatibility','相容性','相容性'),
 ('Performance','效能','效能'),('Stress','壓力','壓力(?:承載)?'),('Reliability','可靠度','可靠度'),('Regression','回歸','回歸'),('Black Box','黑箱','黑箱')]:
    shared=term+r'(?=、|等)' if name in ('Functional','Compatibility','Performance','Stress','Reliability') else '(?!)'
    add(3,'軟體測試',name+' Testing',cn+'測試',name.replace(' ',r'[- ]')+r' test(?:ing|s)?|'+term+'測試|'+shared,
        context=r'測試|test(?:ing|s)?')
add(1,'開發工具','GitHub Copilot','GitHub Copilot')
for i,a in enumerate(base,1):
    a['skill_id']=f'SK{i:04}'
    a['dictionary_version']='1.2'
    a['skill_type']=['','TOOL','PLATFORM','METHOD','CAPABILITY'][a['level']]
    a['negative_pattern']=negative.get(a['name'])
    a.setdefault('context',None)
    a['requires_context']=bool(a['context'] or a['negative_pattern'] or a['name'] in ('R','Go','C','Spring'))
    # 別名清單用於結構欄位精確查找。正文另用 pattern 處理詞形和上下文。
    aliases=set(a.pop('aliases'))
    if a['zh']!=a['name']:
        aliases.add(a['zh'])
    a['aliases_zh']=sorted(x for x in aliases if re.search('[一-鿿]',x))
    a['aliases_en']=sorted(aliases-set(a['aliases_zh']))
if __name__=='__main__':
    assert len({s['name'] for s in base})==len(base)
    save_json(CONFIG/'hard_skills.json',base)
    print('技能字典筆數',len(base))
