// 從主流程輸出建立可篩選的組員複核表。在專案根目錄執行。
import fs from 'node:fs'
import {execFileSync} from 'node:child_process'
import {Workbook, SpreadsheetFile, FileBlob} from '@oai/artifact-tool'
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'))
const pq=p=>JSON.parse(execFileSync('python3',['-c','import sys,json,pyarrow.parquet as pq; print(json.dumps(pq.read_table(sys.argv[1]).to_pylist(),ensure_ascii=False))',p],{maxBuffer:16000000}))
const jobs=fs.readFileSync('results/json/job_analysis.jsonl','utf8').trim().split('\n').map(s=>JSON.parse(s))
const targets=jobs.filter(j=>j.status==='COMPLETED')
const source=pq('data/sampled_100.parquet'), byRef=Object.fromEntries(source.map(r=>[r.ref,r]))
const cv=pq('results/parquet/cv_predictions.parquet'), stats=pq('results/parquet/analysis_summary.parquet')
const checks=read('results/audit.json'),labels=read('config/silver_demand.json')
const cls=read('config/job_categories.json'), ms=read('results/metrics.json')
const wb=Workbook.create({defaultFont:'Helvetica Neue'})
const navy='#15324D',green='#006F69',muted='#405F71',gray='#F0F5F8'
const names=[]
const range=(s,i,j,h=1,w=1)=>s.getRangeByIndexes(i,j,h,w)
const font=(color,bold=false,size=10)=>({name:'Helvetica Neue',size,bold,color})
// 每張表保留一列欄名。外部文字一律當資料，避免公式注入。
function sheet(name,sub,heads,widths,rows,edit=0,ht=32){
 const s=wb.worksheets.add(name);names.push(name)
 s.showGridLines=false;s.freezePanes.freezeRows(5)
 const w=heads.length,h=rows.length
 range(s,0,0).format.columnWidthPx=16
 widths.forEach((d,i)=>{range(s,0,i+1).format.columnWidthPx=d})
 for(const i of [1,2]){
   const a=range(s,i,1,1,w);a.merge();a.values=[[i===1?'LaborLens    /    '+name:sub]]
   a.format.font=i===1?font(navy,true,14):font(muted);a.format.rowHeightPx=i===1?34:26
   if(i===1)a.format.borders={bottom:{style:'thin',color:green}}
 }
 range(s,3,1).format.rowHeightPx=9
 const data=range(s,5,1,h,w)
 data.values=rows.map(row=>row.map(x=>typeof x==='string'&&/^[=+\-@]/.test(x)?"'"+x:x??null))
 data.format.font=font(navy);data.format.rowHeightPx=ht;data.format.wrapText=true;data.format.verticalAlignment='center'
 const head=range(s,4,1,1,w);head.values=[heads]
 if(names.length>1){
   const table=s.tables.add(range(s,4,1,h+1,w),true,'Jobs'+names.length)
   table.style='TableStyleLight1';table.showFilterButton=true
 }
 head.format.fill=green;head.format.font=font('#FFFFFF',true);head.format.rowHeightPx=29
 if(edit){let a=range(s,5,w-edit+1,h,edit);a.format.fill='#FFF2D6';a.format.font=font('#255CA3')}
 return s
}
const summary=sheet('分析總覽','104 與 Hugging Face 各 50 筆。下表依明細計算，職類採 AI 輔助標註，尚未人工裁決。',
 ['項目','職缺數','分母','占比','判讀方式'],[176,95,85,91,470],[
 ['抽樣筆數',null,null,null,'母體為職稱分層樣本，不推估市場規模。'],
 ['目標職類',null,null,null,'第 1 至 15 類納入四主題，包含技能字典零命中者。'],
 ['待複核',null,null,null,'先看「待複核」與「基準預測」。黃色欄位供組員填寫。'],
 ['Python 提及',null,null,null,'同一職缺同一技能只計一次，含僅提及。'],
 ['Python 必要條件',null,null,null,'含可替代的技能，請篩選「硬實力」的可能擇一欄。'],
 ['年資可判讀',null,null,null,'只計數值，0 年與未知分開。另列 14 筆經歷不拘。'],
 ['最低學歷為學士',null,null,null,'未寫明的學歷不列為不限。'],
 ['可辨識證照',null,null,null,'名稱可擷取，包含加分及提及。'],
 ['團隊合作',null,null,null,'包括直接要求和間接工作行為。'],
 ...['全遠端','混合','到班','未知'].map(x=>[x,null,null,null,'以工作地點安排分類。聘僱型態另計。'])])
const formulas=["COUNTA('職業分類'!B6:B105)","COUNTIF('職業分類'!G6:G105,\"納入\")","COUNTA('待複核'!B6:B105)","COUNTIF('硬實力'!D6:D657,\"Python\")","COUNTIFS('硬實力'!D6:D657,\"Python\",'硬實力'!E6:E657,\"REQUIRED\")","COUNT('資格條件'!E6:E94)","COUNTIF('資格條件'!D6:D94,\"BACHELOR\")","COUNTIF('資格條件'!I6:I94,\">0\")","COUNTIF('軟實力'!D6:D191,\"Teamwork\")",...['REMOTE','HYBRID','ON_SITE','UNKNOWN'].map(x=>"COUNTIF('工作型態'!D6:D94,\""+x+"\")")]
range(summary,5,2,13,3).formulas=formulas.map((x,i)=>['='+x,i<3?'=$C$6':'=$C$7','=C'+(6+i)+'/D'+(6+i)])
range(summary,5,4,13).setNumberFormat('0.0%')
range(summary,5,2,13,3).format.fill=gray
const key=j=>[j.ref,j.platform],cat=j=>j.classification,review=j=>j.review.join('、')
sheet('待複核','黃色欄位供兩人各自填寫，再由第三人裁決。以編號對照其他頁的證據。',['編號','來源','職稱','職類','複核原因','甲判讀','乙判讀','裁決與理由'],[80,80,270,200,340,150,150,280],jobs.filter(j=>j.review.length).map(j=>[...key(j),j.title,cat(j).category_name,review(j),null,null,null]),3,58)
sheet('職業分類','抽樣層依職稱判定，參考類別依工作職責判讀。資歷取自職稱。',['編號','來源','職稱','抽樣層','參考類別','範圍','類別名稱','資歷','職責判讀','識別碼'],[78,80,285,90,96,84,205,130,355,330],jobs.map(j=>[...key(j),j.title,byRef[j.ref].stratum,cat(j).category_id,j.work?'納入':'排除',cat(j).category_name,cat(j).seniority,cat(j).reason,j.job_uid]),0,56)
sheet('硬實力','REQUIRED 必要、PREFERRED 加分、MENTIONED 僅提及。可能擇一表示句中含舉例或替代詞，需核對。',['編號','來源','技能','需求程度','可能擇一','詞組','原詞','句號碼','區段','原句證據'],[77,80,178,139,108,145,149,90,130,670],targets.flatMap(j=>j.hard_skills.map(x=>[...key(j),x.skill,x.demand_level,x.possible_alternative?'是':'否',x.skill_group,x.raw_skill,x.sentence_id,x.section,x.evidence])),0,63)
sheet('資格條件','年資單位為年。空白為未擷取，CODE_104 為案例對照值。經歷不拘與未知分開。',['編號','來源','最低學歷','最低年資','最高年資','年資依據','科系','證照數','學歷證據','證照名稱','年資狀態'],[78,80,161,106,103,160,285,92,490,400,180],targets.map(j=>{let q=j.qualification;return [...key(j),q.minimum_degree,q.minimum_years,q.maximum_years,q.years_basis,q.majors.join('、'),q.certifications.length,q.education_evidence,q.certifications.map(r=>r.name).join('、'),q.years_status]}),0,58)
sheet('年資及證照','同一職缺可能有多項條件，年資欄空白代表未擷取到對應界線。',['編號','來源','類型','名稱或條件','下限','上限','依據或需求','證據'],[77,80,98,245,80,80,155,610],targets.flatMap(j=>[...j.qualification.experience.map(x=>[...key(j),'年資',x.kind,x.minimum,x.maximum,x.basis,x.evidence]),...j.qualification.certifications.map(x=>[...key(j),'證照',x.name,null,null,x.demand_level,x.evidence])]),0,62)
sheet('軟實力','EXPLICIT 為直接描述，IMPLICIT 為依行為推測。同一職缺同一能力只計一次。',['編號','來源','軟實力','判讀方式','職類','句號碼','原句證據'],[77,80,217,130,217,95,665],targets.flatMap(j=>j.soft_skills.map(x=>[...key(j),x.soft_skill,x.evidence_type,cat(j).category_name,x.sentence_id,x.evidence])),0,61)
sheet('工作型態','UNKNOWN 表示未能判定。遠端欄位與文字衝突時，優先保留職缺文字的描述。',['編號','來源','工作安排','聘僱型態','原遠端值','工作安排證據','複核原因'],[77,80,149,154,120,657,290],targets.map(j=>[...key(j),j.work.work_mode,j.work.employment_type,String(byRef[j.ref].remote_code??byRef[j.ref].remote??''),j.work.mode_evidence,review(j)]),0,56)
const a=sheet('分組統計','依來源、職業或資歷分組。僅列出有命中的組合，分母包括該組零命中的職缺。',['群組','分析欄位','項目','筆數','組內職缺','占比'],[253,186,300,88,105,95],stats.map(i=>[i.group,i.field,i.value,i.count,i.n,null]),0,28)
range(a,5,6,stats.length).formulas=stats.map((_,i)=>['=E'+(i+6)+'/F'+(i+6)]);range(a,5,6,stats.length).setNumberFormat('0.0%')
const b=sheet('模型評估','AI 參考標註，無獨立人工測試集。role 為職類，demand 為技能需求。NB 為三折分組預測。',['任務','方法','類別','筆數','Precision','Recall','F1','Accuracy'],[115,122,182,89,128,118,111,130],ms.flatMap(m=>['macro avg',...m.classes].map(k=>{let r=m.report[k];return [m.task,m.method,k,r.support,r.precision,r.recall,r['f1-score'],k==='macro avg'?m.report.accuracy:null]})))
range(b,5,5,44,4).setNumberFormat('0.000')
const lab=labels.filter(l=>l.label!=='EXCLUDED')
sheet('基準預測','可篩選 demand 與 PREFERRED，查看加分句的誤判。分類規則為抽樣職稱層，需求規則為整句版本。',['編號','任務','折次','技能','參考標註','規則','NB 預測','NB 一致','職稱或原句','人工修訂'],[76,105,80,137,138,140,135,105,690,181],cv.map(x=>{let i=lab.findIndex(r=>r.job_uid===x.job_uid&&r.skill===x.skill&&r.label===x.reference);return [x.ref,x.task,x.fold,x.skill,x.reference,x.rule,x.nb,x.reference===x.nb?'是':'否',x.task==='role'?byRef[x.ref].title:lab.splice(i,1)[0].evidence,null]}),1,60)
if(lab.length)throw Error('技能樣本比對失敗')
sheet('抽查紀錄','12 筆 AI 輔助檢查，硬實力只核對指定 9 項，軟實力為 13 項。空白表示未知。',['編號','主題','核對項目','參考標註','實際抽取','一致','人工意見'],[82,125,270,170,165,91,310],checks.details.map(x=>[x.ref,x.task,x.label,x.truth,x.pred,x.truth===x.pred?'是':'否',null]),1)
sheet('樣本索引','以編號連結各頁。完整清洗文字與來源原文保留在 data/sampled_100.parquet。',['編號','來源','公司','職稱','地點','來源日期','本文前 180 字','應徵網址','識別碼'],[76,80,225,280,240,145,580,470,390],source.map(x=>[...key(x),x.company,x.title,x.location,x.snapshot,x.clean.slice(0,180),x.url,x.job_uid]),0,96)
sheet('標籤對照','每一筆只取一個主要職類。規則僅用於抽樣，職責判讀由 AI 輔助。',['類別','職類','範圍','職稱比對規則'],[85,275,119,620],cls.map(x=>[x.id,x.name,x.id<=15?'納入':'排除',x.pattern]),0,52)
// 不新增或刪除原 14 表中的資料列來湊分母。以下附上來源欄位與查核依據。
const audit=read('results/104_source_check.json')
const yearsCN=x=>x.period_status==='MINIMUM'?x.years+' 年以上':x.period_status==='NO_REQUIREMENT'?'經歷不拘':'未知'
sheet('104 逐筆核對','共 50 筆。工時為 jobRo 推定，實習由職稱另判。工作安排優先使用明確文字。',['編號','職稱','學歷原值','最低學歷','period','年資解讀','遠端碼','遠端提示','jobRo','工時推定','工作安排','聘僱類別','複核原因','職缺連結'],[80,258,162,172,90,113,91,119,90,125,126,128,294,300],jobs.filter(j=>j.source_104).map(j=>{const x=j.source_104;return [j.ref,j.title,x.optionEdu,x.degree,x.period,yearsCN(x),x.remoteWorkType,x.remote_hint,x.jobRo,x.hours_hint,j.work?.work_mode??'範圍外',j.work?.employment_type??'範圍外',review(j),byRef[j.ref].url]}),0,58)
sheet('104 公開案例','依職稱、公司或內文及地區配對 104 公開列表。欄位比較為最低學歷及年資，列表可能更新。',['職缺碼','樣本','職稱','period','公開經歷','學歷原值','公開最低學歷','比對','公司','地區','104 公開列表網址'],[100,84,282,92,118,151,145,85,265,148,545],audit.checks.map(a=>[a.slug,a.ref??'其他',a.title,a.period,a.period_label,a.optionEdu,a.minimum,a.match?'相符':'待查',a.company,a.location,a.url]),0,64)
const periods=read('config/104_codes.json').period
const decodeField=(f,k)=>{
 if(f==='period')return k==='0'?'經歷不拘':periods[k]+' 年以上'
 if(f==='remoteWorkType')return ['未標示','全遠端提示','部分遠端提示'][+k]
 if(f==='jobRo')return ({1:'推定全職',2:'推定兼職'})[k]??'待核對'
 const arr=JSON.parse(k)
 return arr.length===6?'學歷不拘':['','待核對','高中','專科','大學','碩士','博士'][Math.min(...arr)]
}
sheet('104 代碼分布','以最新有描述的 4,411 筆職缺為分母。學歷保留所有選項，解讀只表示最低門檻。',['欄位','原始代碼','筆數','解讀','證據與限制'],[182,213,118,190,518],Object.entries(audit.frequencies).flatMap(([f,v])=>Object.entries(v).map(([k,n])=>[f,k,n,decodeField(f,k),({period:'17 筆列表案例涵蓋本批 10 種代碼',optionEdu:'含 1 且未列齊六碼時，先保留待核對',remoteWorkType:'標籤只顯示遠端工作，全遠端或混合依職稱交叉判讀',jobRo:'依職稱模式推定，缺少官方代碼字典'})[f]])),0,31)
wb.recalculate()
fs.mkdirSync('reports',{recursive:true})
const path='reports/四主題分析與複核.xlsx'
await(await SpreadsheetFile.exportXlsx(wb)).save(path)
console.log('完成',names.length,stats.length,summary.getRange('C6:C18').values)
if(process.env.CHECK_DIR){
 const dest=process.env.CHECK_DIR
 for(let i=0;i<names.length;i++){
   const img=await wb.render({sheetName:names[i],range:'A1:F9',scale:0.65,format:'png'})
   fs.writeFileSync(dest+'/tab'+i+'.png',new Uint8Array(await img.arrayBuffer()))
 }
 const back=await SpreadsheetFile.importXlsx(await FileBlob.load(path))
 console.log('回讀',back.worksheets.getItem(names[0]).getRange('C6:C18').values)
}
