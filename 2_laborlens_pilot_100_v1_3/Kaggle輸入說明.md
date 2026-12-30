# Kaggle 分流任務輸入

本包僅含輸入與規格，無推論結果。完整專案中使用 config/prompt.txt 及 results/所選策略的任務檔。平衡版獨立包將提示和任務檔放在同一層。

- 每行一份請求，GPU 0 使用 gpu_part_0.jsonl，GPU 1 使用 gpu_part_1.jsonl。若使用完整 gpu_tasks.jsonl 或等價的 gpu_tasks.parquet，請勿再同時執行分片。三種策略也不應同時重複執行。
- 新版格式和 v1.2 的純單句腳本不同，不能直接使用舊腳本。未來執行時以 prompt.txt 為系統訊息，僅將 payload 序列化成使用者訊息。不得把分流規則、推測標籤、人工答案送給模型。task_id 與 cache_key 留在外層。
- 每個結果應以兩個索引回填。輸出物件的 items 必須完整涵蓋 target_skills，每項恰好一次，證據是原句連續子字串，條件關係及列舉值須合法。舉例不直接列為必備，遇到無法判定的條件保留 needs_review。重試失敗的結果請另列人工清單。
- 部署前鎖定模型權重版本及生成參數，再更新 config/routing.json 中的模型版本並重新產生任務鍵。原文和上下文仍可能含公司及聯絡資訊，使用外部環境前請依專題權限處理。
