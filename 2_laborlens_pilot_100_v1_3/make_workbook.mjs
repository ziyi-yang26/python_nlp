// 運行目錄為 v1.3 專案。讀取已計算的結果，完全離線產生 Excel。
import fs from 'node:fs'
import {Workbook, SpreadsheetFile, FileBlob} from '@oai/artifact-tool'
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'))
const S=read('results/summary.json'), C=read('config/routing.json'), W=read('results/workbook.json')
const keys=Object.keys(S), N=k=>C.strategies[k].name
const code=x=>({RULE_DIRECT:'CPU',LLM_REQUIRED:'候選',HUMAN_REVIEW:'人工'})[x]
const join=a=>a.join('、'), why=a=>join(a.map(k=>C.weights[k][1]))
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
const overview=sheet('策略總覽','相同 674 句。候選代表待送 GPU，尚無推論結果。黃底欄供組員複核。先看「策略差異」及「人工複核」。',
 ['策略','分數門檻','CPU 句','候選句','人工句','總句數','候選占比','減少請求','輸入字元','全送字元','字元減幅','抽查句'],
 [112,92,93,93,92,91,106,110,121,120,108,98],keys.map(k=>[N(k),S[k].threshold,null,null,null,null,null,null,S[k].chars,S[k].baseline_chars,null,S[k].cpu_audit]),0,39)
// 路徑計數來自逐句表。字元是固定提示詞加上 JSON 文字長度。
for(let i=0;i<3;i++){
 const l='DEF'[i],r=i+6
 range(overview,i+5,3,1,6).formulas=[['CPU','候選','人工'].map(a=>'=COUNTIF(\'逐句分流\'!'+l+'6:'+l+'679,"'+a+'")').concat(['=SUM(D'+r+':F'+r+')','=E'+r+'/G'+r,'=1-H'+r])]
 range(overview,i+5,11).formulas=[['=1-J'+r+'/K'+r]]
}
range(overview,5,7,3,2).setNumberFormat('0.0%')
range(overview,5,11,3).setNumberFormat('0.0%')
range(overview,6,1,1,12).format.fill='#D7EFEB'
for(let [idx,line] of [
 [10,'建議先採平衡版。保守版多留 103 句，積極版再少送 80 句。這兩批都是優先複核的邊界案例。'],
 [11,'一句只計一次。只要有技能待送 GPU 就歸為候選，其他技能仍保留 CPU 結果。平衡版有 18 句同時包含兩種路徑。'],
 [12,'詞義、語境、擇一及跨段衝突會提高分數。否定、擇一、混合、衝突及跨句等優先規則可越過門檻。'],
 [13,'數量依分流實測。未執行 Qwen3，字元減幅不能當成 Token、費用、延遲或模型準確率。'],
 [14,'對照表中的分數是風險點數。需求判斷請看「逐技能分流」的 CPU 標籤。候選及人工列保持空白。']]){
 let a=range(overview,idx,1,1,12);a.merge();a.values=[[line]];a.format.font=font(idx===10?green:muted,idx===10,11);a.format.rowHeightPx=32
}
const skillSummary=sheet('任務統計','計數單位為職缺 × 句子 × 技能。GPU 技能合併後才成為請求。抽查另從 CPU 句中抽出。',
 ['策略','CPU 技能','候選技能','人工技能','技能合計','同句混合','候選職缺','合併請求','分片 0','分片 1','重複快取鍵'],[135,116,123,114,113,120,115,115,95,95,134],
 keys.map(k=>{let x=S[k],p=x.skill_paths;return [N(k),p.RULE_DIRECT,p.LLM_REQUIRED,p.HUMAN_REVIEW,null,x.mixed,x.gpu_jobs,x.requests,...x.parts,x.cache_duplicates]}))
range(skillSummary,5,5,3).formulas=keys.map((k,i)=>['=SUM(C'+(i+6)+':E'+(i+6)+')'])
const groups=keys.flatMap(k=>S[k].groups.map(g=>[N(k),g.dimension==='platform'?'來源':'職類',g.group,g.jobs,g.n,g.paths.RULE_DIRECT||0,g.paths.LLM_REQUIRED||0,g.paths.HUMAN_REVIEW||0,null]))
const gs=sheet('來源及職類','同一筆資料會分別出現在來源和職類統計。先篩選一個維度，再依候選量或占比排序。',
 ['策略','分組','來源或職類','職缺數','句數','CPU','候選','人工','候選占比'],[105,100,282,104,99,92,92,92,120],groups)
range(gs,5,9,groups.length).formulas=groups.map((_,i)=>['=H'+(i+6)+'/F'+(i+6)])
range(gs,5,9,groups.length).setNumberFormat('0.0%')
sheet('風險規則','各數字為候選句中命中該原因的句數。原因可重疊，同一原因在同句只計一次。',['原因','規則鍵','加分','優先送審','保守','平衡','積極'],[318,209,91,116,105,105,105],Object.entries(C.weights).map(([key,[pt,desc]])=>[desc,key,pt,C.always_gpu.includes(key)?'是':key==='EXAMPLE'?'正向要求':'否',...keys.map(k=>S[k].reasons[key]??0)]))
const sr=W.sentences
const common=x=>[x.ref,x.sentence_id,...keys.map(k=>code(x[k]))]
const first=['編號','句序','保守','平衡','積極']
sheet('逐句分流','每一列對應一個候選句。風險顯示句內最高分，實際決策依技能與優先規則。原文過長時可用編輯列檢視。',
 [...first,'來源','最高分','平衡候選技能','平衡 CPU 技能','職類','原始段落標題','目標句','前句','後句','跨句前導語','補充原文','平衡任務 ID'],
 [86,77,88,88,88,82,90,282,254,200,260,690,440,440,240,400,264],
 sr.map(x=>[...common(x),x.platform,x.max_risk,join(x.gpu),join(x.cpu),x.category,x.heading,x.target,x.previous,x.following,x.anchor,join(x.linked),x.task_id]),0,72)
sheet('逐技能分流','需求邏輯為初步提示，待判讀的技能不填 CPU 標籤。跨段衝突另附對照原句。',
 ['編號','句序','技能','保守','平衡','積極','分數','平衡 CPU 標籤','決策原因','風險依據','條件提示','原詞','次數','目標句','對照證據'],
 [78,75,203,86,86,86,74,170,210,330,157,154,76,610,455],
 W.skills.map(x=>[x.ref,x.sentence_id,x.skill,...keys.map(k=>code(x[k])),x.risk,x.cpu_label,x.route_reason,why(x.reasons),x.logic_hint,x.raw_skill,x.occurrences,x.target,join(x.other_evidence)]),0,58)
sheet('策略差異','這些句子的主要路徑會隨門檻改變。請先比對上下文，再填寫人工判斷。',['編號','句序','保守','平衡','積極','最高分','原句','風險依據','人工建議路徑','理由'],[81,78,82,82,82,89,608,365,158,279],
 sr.filter(x=>x.conservative!==x.aggressive).map(x=>[...common(x),x.max_risk,x.target,why(x.reasons),null,null]),2,71)
sheet('人工複核','平衡版正式人工佇列。缺少證據可填未知，勿單靠職稱推論要求。',['編號','句序','技能','原因','原句','後句','人工標籤','理由'],[83,80,199,260,320,370,157,269],W.human.map(x=>[x.ref,x.sentence_id,x.skill,x.manual,x.target,x.following,null,null]),2,77)
sheet('CPU 抽查','平衡版按來源各抽取至少一成 CPU 句。同一句多個技能各列一行，保留兩位組員的獨立判讀欄。',['編號','句序','技能','來源','標題','原句','甲判讀','乙判讀','裁決及理由'],[78,72,191,85,211,585,154,154,270],
 W.skills.filter(x=>W.sample.some(y=>x.ref===y.ref&&x.sentence_id===y.sentence_id)).map(x=>[x.ref,x.sentence_id,x.skill,x.platform,x.heading,x.target,null,null,null]),3,68)
sheet('平衡候選','每個請求只包含尚需判讀的技能。標題及原句可回查逐句表。沒有模型預測。',['任務 ID','編號','句序','待判讀技能','原句','原因'],[267,80,80,300,601,345],
 sr.filter(x=>x.task_id).map(x=>[x.task_id,x.ref,x.sentence_id,join(x.gpu),x.target,why([...new Set(W.skills.filter(t=>t.ref===x.ref&&t.sentence_id===x.sentence_id&&t.balanced==='LLM_REQUIRED').flatMap(t=>t.reasons))])]),0,72)
wb.recalculate()
const file='reports/GPU任務分流與複核.xlsx'
await(await SpreadsheetFile.exportXlsx(wb)).save(file)
const check=await SpreadsheetFile.importXlsx(await FileBlob.load(file))
console.log(check.worksheets.getItem(names[0]).getRange('D6:G8').values)
if(process.env.CHECK_DIR){
 for(let i=0;i<names.length;i++){
  const p=await wb.render({sheetName:names[i],range:i===0?'A1:M16':'A1:H9',scale:0.74,format:'png'})
  fs.writeFileSync(process.env.CHECK_DIR+'/r13_'+i+'.png',new Uint8Array(await p.arrayBuffer()))
 }
}
