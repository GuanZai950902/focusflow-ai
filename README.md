# LangFlow：英文／日文教學影片 AI 問答

老師上傳語言課影片 → 自動轉逐字稿 → 切段並向量化 → 學生用中文提問 → 系統回答並附**影片時間點**，點了直接跳到老師講解的位置。找不到依據時明確回覆「資料不足」，不編造。

> 本專題參考系上專題展作品「FocusFlow AI」（第 115413 組）的功能構想，系統為自行重新設計與實作，並以 AI 協助開發。
> 範圍刻意縮小為：英文與日文兩種課程、學生與老師兩種角色。

## 功能
| 類別 | 說明 |
|---|---|
| 帳號 | 學生自助註冊；老師須輸入註冊碼；PBKDF2 密碼雜湊；連續失敗 5 次鎖定 15 分鐘；教師可進入管理後台，已存在的管理員角色會遷移為教師 |
| 個人資料 | 修改姓名、Email、密碼（改 Email／密碼須輸入目前密碼）；頭像（JPEG／PNG／WebP、1 MiB 內，檢查檔頭，僅本人登入後可讀） |
| 忘記密碼 | Email 寄 6 位數驗證碼，10 分鐘有效、錯 5 次失效、一次性；不論帳號是否存在回應相同（防探測）；60 秒內不重複寄 |
| 課程管理 | 老師建立英文／日文課程；草稿、已發布、封存；編輯、刪除 |
| 修課名單 | 以 Email 加入、批次匯入（最多 200 筆，無帳號者用學號當初始密碼，逐筆回報略過原因）、撤銷；學生只看得到有修課且已發布的課 |
| 影片 | 上傳影片檔（500MB 內）或 YouTube 連結＋字幕檔；重複 YouTube 影片擋下；狀態與失敗重試；可刪除 |
| 批次上傳 | 一次最多 10 支；字幕依檔名對應；單支失敗不影響其他；批次狀態一覽、可重試失敗項目 |
| 影片掛載 | 既有影片可掛載到自己的其他課程，兩門課共用同一份逐字稿；解除掛載不刪影片；主課程被刪時自動移交；刪除、掛載、解除時清除相關課程的 FAQ 快取 |
| 轉寫 | faster-whisper 語言自動偵測（中文講解夾外語例句）；也可直接上傳 .srt／.vtt |
| 檢索 | 每段 ≤220 字／45 秒，向量化後以餘弦相似度檢索 |
| 問答 | 回答附來源片段與起訖時間，點擊跳轉；低於門檻回覆「資料不足」；可多輪追問並依對話分組保存，學生可開啟最近對話續談；教師可查看課程學生對話並直接回覆；失敗可重試；問題 ≤50 字、每人每日 5 題（教師可個別調整）、每人與全站每月配額 |
| FAQ 快取 | 無對話歷史的問題若與既有常見問題高度相似，直接回覆快取 |
| 觀看進度 | 開啟事件；本機與 YouTube 影片播放位置達 80% 記為完成（同一影片只計一次）；老師看得到完成人數 |
| 儀表板 | 學生：近 7 天與累計提問、平均影片完成率、今日剩餘提問、未讀通知、最近提問。企畫書另列「回答命中率」，但未定義計算方式，依目前決定先不顯示。教師：課程總數、索引片段數、最常被引用影片，以及各課近 7 天提問、拒答、測驗題庫數、處理失敗影片與全站管理面板 |
| 站內通知 | 影片處理完成／失敗、教師回覆、系統公告；未讀數、標為已讀 |
| LINE Bot | 學生由網站產生一次性綁定碼，在 LINE 綁定並切換修課課程後提問；網頁與 LINE 共用提問額度 |
| YouTube | 設定 OAuth 後，本機課程影片以「不公開」上傳，影片可重試上傳 |
| 問題回報 | 學生與老師送出（類別、影響程度、描述、最多 3 張截圖，每張 10 MiB 內）；教師更新狀態與備註；截圖僅教師與回報者可讀 |
| 管理後台 | 全站統計、使用者角色與啟用狀態、學生個別每日提問額度、課程授課教師指派、全站影片清單、回報篩選與處理、發送公告 |
| 教師對話 | 教師可查看所授課程學生與 AI 的對話，並以教師身分回覆；學生端會清楚標示老師回覆 |
| 影片測驗 | 教師逐題建立影片題庫（每課最多 40 題，含選項、正解、詳解與來源影片）；學生每次隨機作答 5 題，交卷後可看解析並重抽新題 |
| 示範登入 | 登入頁提供學生／老師一鍵登入（`DEMO_MODE=1` 時才有） |

### 外部整合設定
- **LINE Bot**：設定 `LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`，並在 LINE Developers 將 Webhook URL 設成 `https://你的網域/api/line/webhook`，開啟 Use webhook。`LINE_BASIC_ID` 為選填，用來顯示加好友連結。外部測試需要可從網際網路連到的 HTTPS 網址。
- **YouTube 上傳**：設定 `YOUTUBE_CLIENT_ID`、`YOUTUBE_CLIENT_SECRET`、`YOUTUBE_REFRESH_TOKEN`。OAuth 同意範圍需包含影片上傳與更新隱私權（`youtube.upload` 與 `youtube.force-ssl`）。若未設定 OAuth，影片留在本機伺服器播放。
- LINE 與 YouTube 狀態頁只顯示憑證是否已設定，不代表已實際連線成功；需用測試帳號完成綁定及上傳確認。LINE webhook 會驗證簽章並略過重複投遞事件。
- YouTube 上傳需要 Google Cloud 已啟用 YouTube Data API v3。
- 影片測驗題目由教師根據影片內容建立；系統不爬取影片或自動生成未核實的題目。

## 評測
`python eval/run_eval.py` 以 6 支教學字幕、20 題（14 題該答、6 題不該答）量測檢索品質，結果在 `eval/RESULTS.md`。
離線模式的結果：首位來源正確 12/14、前幾名含正確片段 14/14、該答卻拒答 0/14、不該答正確拒答 5/6。**設定 `GEMINI_API_KEY` 後請再跑一次**，兩份結果可並列比較。

Gemini Embeddings 已區分文件索引與問答查詢用途；對既有 Gemini／離線索引不會自動重做，避免未告知就消耗 API 額度。需先備份資料，再執行 `python ops/reindex_gemini.py` 查看待重建數量；確認後加 `--apply` 才會呼叫 Gemini，批次最多 50 段。Gemini API 錯誤會明確回報，不會假裝成功並退回逐字稿文字。

## 已知限制
- **離線模式會誤答**：短問題若與教材共用幾個常見字，分數可能高過門檻（例如日文課問「量子力學」），日文助詞題的排序也較弱。正式展示請用 Gemini 模式。
- **未完成端到端確認**：Gemini 回答品質、faster-whisper 實際影片轉寫、真實 SMTP 寄信、YouTube 實際影片上傳、MP4／H.264 播放。LINE 綁定與 webhook 已完成設定，但正式 HTTPS 網址仍需在部署時提供。
- 舊短影音資料與 API 暫留作資料保留；課程介面已改用影片測驗，舊短影音功能不再顯示。
- 示範教材的「影片」是字幕檔，沒有實體影片，所以示範資料點時間點只會顯示該段文字；要看到實際跳轉請上傳真影片。
- 尚未做負載測試。

## 測試
離線整合測試使用暫存資料庫，並清空 Gemini、LINE、YouTube、SMTP 設定；測試字幕只在暫存資料庫中標記為 fixture，以便驗證問答與 LINE 流程，不會改動正式 `data/` 或呼叫外部 API。

- `tests/test_api.py`（36 項）：授權、名單匯入、鎖定、FAQ、多輪問答、進度、通知與教師管理入口。
- `tests/test_flywheel.py`（17 項）：管理員轉教師、教師對話回覆、40 題題庫上限、隨機五題、交卷解析、停用題目與影片解除掛載。
- `tests/test_completeness.py`（48 項）：批次上傳、影片掛載、頭像、忘記密碼、回報截圖、配額、儀表板及舊短影音 API 分頁。
- `tests/test_gemini_mock.py`（5 項）：Gemini 查詢／文件 task type 和 API 失敗提示，使用模擬、不耗額度。
- `tests/test_line_mock.py`（10 項）：LINE 綁定、課程選擇、問答引用、重複事件與撤銷修課，使用模擬、不連外。

安裝測試依賴後，使用隔離資料庫一次執行，測試執行器會明確停用 Gemini、LINE、YouTube 與 SMTP，且不會讀寫正式 `data/`：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tests\run_offline.py
```

## 兩種運作模式
- **Gemini 模式**（設定 `GEMINI_API_KEY`）：語意向量與回答由 Gemini 產生，準確度較高。
- **離線模式**（不設定金鑰）：內建 n-gram 向量，不需外部服務，適合展示與測試，語意理解較弱。

## 本機執行
```bash
pip install -r requirements.txt
cp .env.example .env      # 複製後編輯；啟動時會讀取 .env，作業系統環境變數優先
python seed.py            # 建立示範帳號與六門示範課程
uvicorn main:app --reload
```
開啟 http://localhost:8000，登入頁可直接點「學生／老師」一鍵登入；也可手動輸入帳號 `student` 或 `teacher`，兩者的示範密碼都是 `demo1234`。系統沒有管理員帳號；教師登入後可使用管理後台。線上 Demo 的學生與教師登入資料也使用這兩組帳號，並在 Railway 設定相同密碼；正式部署請用 `REGISTRATION_ENABLED=0` 關閉自行註冊。

若要將既有本機示範資料重設成六門課、清除問答歷史與進度，並還原學生與教師兩個示範帳號，先備份資料庫後執行：
```bash
python ops/reset_demo_data.py          # 預覽
python ops/reset_demo_data.py --apply # 執行重設
```

### Windows 語音辨識環境
本機已將 `faster-whisper` 固定在 `requirements.txt`，用專案虛擬環境啟動，避免套件裝到其他 Python。PowerShell 在專案資料夾執行：
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# 若尚未建立 .env，先複製範例；不要覆蓋已填好的 .env
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```
語音辨識使用 `WHISPER_MODEL=small`、CPU/int8；模型快取在 `data/hf_cache`，第一次設定已預載。要讓管理後台顯示 Whisper 已安裝，必須用 `.venv` 的 Python 啟動服務。

## 部署
**正式對外前請設定 `DEMO_MODE=0`，並設定至少 32 字元的隨機 `SECRET_KEY` 與至少 12 字元的 `TEACHER_CODE`；示範帳號的密碼是公開的。**正式環境設定不完整時，程式會拒絕啟動。請勿將 `.env` 放進版本控制或貼到聊天中。

正式部署檔案與步驟見 [DEPLOYMENT.md](DEPLOYMENT.md)。目前提供 Docker Compose 與 Railway Dockerfile 啟動設定；部署仍需持久化 Volume、環境變數與實際服務憑證。

本系統目前部署架構是 FastAPI、單一 HTML 前端與 SQLite；目前尚未遷移成企畫書所列的 React、Node.js、MongoDB Atlas。若評分要求指定技術架構，應先另立遷移工作，完成資料模型對照、API 相容層、資料轉移與回復方案後再切換，不能只更換部署指令。

正式主機需使用可持續保存的磁碟，設定 `DATA_DIR` 指向該磁碟，並以 HTTPS 反向代理公開服務。不要直接把未加密的 Uvicorn 開發伺服器公開到網際網路。對外前關閉示範登入、替換管理用密鑰與老師註冊碼、限制主機防火牆，並確認上傳檔案與資料庫的備份位置。

本機啟動可沿用上方 `.venv` 指令；正式服務請去除 `--reload`，將 Uvicorn 綁定到反向代理可存取的本機位址，再由 IIS、Nginx 或其他校方支援的 HTTPS 代理提供 TLS。語音辨識（faster-whisper）需要較多資源，資源較少的主機可改上傳字幕檔。

### 備份與還原

在專案根目錄建立 SQLite 線上快照，並把 `data/uploads/` 一起打包（Whisper 模型快取不納入備份）：

```powershell
.\.venv\Scripts\python.exe ops\backup_data.py
```

備份會放在 `backups/`，不包含 `.env`。備份檔含學生資料與上傳媒體，請放在受保護的位置；目前 ZIP 未加密。正式環境應定期將備份複製到另一個磁碟或校方核准的儲存空間。

還原前先停止 LangFlow，再指定備份檔並明確確認：

```powershell
.\.venv\Scripts\python.exe ops\restore_data.py .\backups\langflow-YYYYMMDD-HHMMSS.zip --confirm
```

還原程序會先驗證 ZIP 路徑和 SQLite 完整性、為現有資料建立還原前備份，並保留原本的上傳資料夾；確認完成後再重新啟動服務。不要在服務仍運作時還原資料庫。

正式環境檢查清單與企畫書架構遷移步驟見 [DEPLOYMENT.md](DEPLOYMENT.md)。

## 架構
`static/index.html`（前端）→ `main.py`（FastAPI：帳號、課程、影片處理、檢索、問答、學習飛輪）→ SQLite。`sample_data/` 為 6 支示範教學字幕，也可直接上傳展示。

