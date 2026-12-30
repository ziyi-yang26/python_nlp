# 100 筆職缺分析試作 v1.2

本版依 3.1～3.7 擴充技能字典。請先看 [改善前後與查核方法](技能改善說明.md) 及 Excel 第 18～24 張工作表。另保留前一版的 [104 代碼核對說明](104_代碼核對.md) 作為歷史紀錄。

建議先看 [六頁分析報告](reports/職缺分析_100筆.pdf)，再開 [四主題分析與複核](reports/四主題分析與複核.xlsx)。組員若要填寫複核意見，請先另存副本，以免重建報表時覆蓋。

## 這批資料怎麼看

- 104 與 Hugging Face（HF）各 50 筆。100 筆都做 17 類職業判讀。前 15 類共 89 筆進行四主題抽取，104 占 44 筆、HF 占 45 筆。第 16 類 Non-IT Related 5 筆、第 17 類 Other IT-Related 6 筆保留分類，四主題狀態為 OUT_OF_SCOPE。未做產業、FP-Growth、Dashboard 或模型微調。
- 編號 J001 至 J100 方便在此批資料核對。跨批關聯請用 job_uid 與內容雜湊。Excel 的「待複核」有 28 筆，含 5 筆技能原值待核對、7 筆遠端欄位與文字不一致、6 筆職稱與職責分歧等，原因可重疊。「基準預測」可依參考標籤及 NB 是否一致篩選。
- 硬實力共 898 組職缺與技能，以下例子只看工作描述。Data Engineer 的 4 筆皆有 SQL、3 筆有 Apache Spark。Frontend Engineer 的 6 筆有 5 筆提到 React。DevOps Engineer 的 6 筆中 CI/CD、IaC 各有 5 筆。這是小樣本的提及次數，詳見「分組統計」。
- 學歷 35 筆未知。31 筆有科系，104 的「資訊工程相關」有 16 筆、HF 的 Computer Science 有 11 筆，中英名稱保留各自來源。9 筆提到可辨識的證照。最低年資取明確相關經驗下限的最大值，排除選配、加分與特定工作子條件。61 筆有數值，其中 30 筆是代碼推算、31 筆來自文字。中位數 3 年，14 筆經歷不拘與 14 筆未知均不納入。
- 13 類軟實力共 186 組。7 筆 Full-Stack Engineer 中 6 筆有問題解決，6 筆 Frontend Engineer 全部有團隊合作。職稱標為 SENIOR 的 22 筆中 21 筆有團隊合作、12 筆有問題解決。另 62 筆職稱資歷未知，無法推論各資歷層之間的差異。
- 可全遠端 13 筆、混合 13 筆、明確到班 6 筆、未知 57 筆。工作安排與聘僱型態分開，前者以職缺文字優先。remote=True 僅在無文字依據時暫作遠端。remote=False 或代碼 0 不足以認定到班。可選遠端或混合者以可全遠端計並標示待查。
- 104 學歷及年資依 config/104_codes.json 對照。完整六碼代表學歷不拘，含 1 的非完整組合保留待核。period 為 0 時記經歷不拘，未見的代碼保留未知。remoteWorkType 1、2 暫解為遠端、混合。jobRo 1、2 暫解為全職、兼職。104 與 HF 來源、語言、結構化欄位及篇幅不同，未據此推算國家差異。

## 在本機重跑

在此專案目錄使用 Python 3.12。已備有全部分析結果，重跑會更新 data、schemas 及 results。初次安裝套件與下載 NLTK 資源需網路，已安裝者可直接用後兩行離線重跑。

```bash
python3 -m pip install -r requirements.txt
python3 -m nltk.downloader punkt_tab
python3 -B run_pipeline.py
python3 -B verify.py
```

如需從本機兩個來源重新驗證抽樣，改用以下指令。程式只讀原始來源。如果抽到的 ID、編號或內容雜湊改變，程序會停止，避免把舊標註配到新資料。來源計數檔為本次快照記錄。

```bash
python3 -B run_pipeline.py --resample /Users/ziyi/bigdata_website/python_nlp
```

報表已產生，可直接開啟。重建此批 PDF 另需 reportlab 和微軟正黑體，其他電腦可用 REPORT_FONT 指定相容的繁中字型 TTF，再執行 `python3 make_report.py`。重建 Excel 使用提供 @oai/artifact-tool 的 Node.js 環境及上述 Python 套件，執行 `node make_workbook.mjs`。報告文字、試算表公式範圍與驗證檢查針對這批資料，換批需重新計算與審閱。

## 抽樣與分析流程

1. src/sample_data.py 分批讀取 104_unique_data 的 22,531 筆快照，依 jobNo 保留最新有描述版本，共 4,411 個候選 ID。HF 採 1_hugginface_unique_data_have_description 中已去重的 333,653 筆資料，使用 description_html。去除 HTML、隱藏內容及多餘空白，保留換行。依中文或英文可讀性篩選。以職稱規則分層，種子 42 對識別碼計算固定排序，先取前 15 類每來源各 3 筆，另外各取 5 筆邊界案例。入選樣本不重複 ID、網址或相同清洗內文。無法涵蓋未命中職稱規則的長尾職稱。
2. config/silver_roles.json 是這 100 筆的 AI 輔助參考判讀，含理由。主流程直接讀取這份分類決定範圍。沒有自動為新職缺產生職責標註。職稱規則與 Naive Bayes 的預測另存供比較。
3. src/extract.py 以 NLTK 英文 Punkt 斷句，中文用標點與換行切分。224 項技能字典、段落及小句規則辨識需求。description_skills 只看描述，hard_skills 加入 104 的 pcSkills。每個職缺每項技能依必要、加分、提及、未明示順序留一筆。possible_alternative 為句中替代或舉例提示，不能直接當成全部單項必備。軟實力分明示與行為推測。證據位置採清洗文字的 Python 字元索引，左含右不含。
4. src/schema.py 以 Pydantic 驗證 100 筆，輸出 schemas 中整筆、分類及四主題的 JSON Schema。硬、軟技能子規格各描述一個元素。results/json/job_analysis.jsonl 每行一個完整職缺，results/parquet/ 為 14 張明細表，含 104 原碼表。data/ 保留樣本、清洗結果、原文句子位置及來源計數。analysis_summary 表的分母為對應組內所有目標職缺，未命中的組合不輸出列。
5. src/evaluate.py 使用詞與字元 TF-IDF、Complement Naive Bayes。以同來源同公司或字元 8-gram Jaccard 相似度達 0.65 歸組，三折分組驗證。每折只在訓練集擬合特徵。職類用職稱與前段文字，技能需求用技能和原句。150 筆 AI 參考技能句排除一筆英文動詞 excel 誤配，149 筆來自 82 個職缺。需求規則基準取整句，主結果進一步使用分句與例外規則，兩者可能不同。
6. results/metrics.json 存分類指標及混淆矩陣，列為參考、欄為預測。results/audit.json 為 12 筆 AI 輔助對照，僅核對指定 9 項硬實力、13 項軟實力、最低學歷、最低年資與工作安排。results/verification.json 含工作安排及學歷的抽查矩陣。無人工盲測，規則曾依這批樣本修正，職稱規則又參與抽樣，分數僅供檢查流程。未標註的科系與證照等不可推報準確率。
7. verify.py 檢查唯一性、證據位置、主題範圍、統計分母、跨折群組、預測矩陣、Excel 快取與錯誤儲存格。另檢查 17 個代碼案例、未知代碼與年資分組。

## 後續 GPU 與擴充

本機未執行 Qwen。results/json/kaggle_input.jsonl 為字典命中候選句，共 674 句。另附 kaggle_infer.py，已驗證分片，未驗證真實 GPU 推論。需在允許使用這批文字的環境自行掛載 Qwen3-8B 權重及 torch、transformers、accelerate、bitsandbytes。程式不下載或上傳資料。兩個程序各使用一張卡，輸出帶 task_id 的獨立 JSONL，重跑略過成功項。改權重請換 --version。先在小量資料校驗，勿直接覆寫規則結果。

```bash
python3 kaggle_infer.py --dry-run --shards 2 --shard 0
python3 kaggle_infer.py --dry-run --shards 2 --shard 1
```

實際執行時移除 --dry-run，分別加上 --gpu 0、--gpu 1，以及 --model 本機權重目錄和 --input 候選句檔案。674 句只涵蓋字典已找到的詞，另需從未命中句與只有專業能力的職缺抽查漏詞。建議優先補上加分段落標題、前後句和否定／擇一條件。用兩位組員獨立標註與裁決建立新的保留集，測量各類召回率、Macro F1、每千筆耗時和複核量。

擴至數十 GB 時將來源放 HDFS，由 YARN 上的 PySpark 依來源和 ID 取最新有效快照，透過 Iceberg 管理歷史、分類及主題表。用內容雜湊、規則與模型版本做增量更新。以候選分桶或 MinHash 取代本批分組時的全配對比較，按批次處理疑難句。這次沒有部署叢集，字元減少量不能等同於 GPU 成本下降。
