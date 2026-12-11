# LangFlow 正式部署與資料維運

## 目前部署型態

目前應用使用 FastAPI、單一 HTML 前端和 SQLite。它尚未符合企畫書的 React、Node.js、MongoDB Atlas 技術組合。若評分明確要求該架構，請依下方遷移階段進行；若評分以可展示的功能為主，可先用目前架構部署。

## 正式環境清單

1. 將 `DEMO_MODE` 設為 `0`，改用新的隨機 `SECRET_KEY` 和 `TEACHER_CODE`。
2. 設定持續保存的 `DATA_DIR`。SQLite 資料庫及課程上傳影片都依賴該目錄，不能放在重啟後會清空的暫存磁碟。
3. 使用校方或主機商提供的 HTTPS 反向代理，將流量轉送至只綁定本機的 Uvicorn；正式啟動不要加 `--reload`。
4. 設定並逐項驗證 SMTP、LINE Webhook、YouTube OAuth 和 Gemini。LINE Webhook 需要公開 HTTPS 網址。
5. 限制管理介面、主機及備份檔的存取權。`.env` 和備份都含有敏感資料，`.env` 不應放進版本控制。
6. 首次部署後建立備份，並在另一個可清除的測試資料目錄演練還原。

## Docker Compose 部署骨架

專案根目錄提供 `Dockerfile` 和 `compose.yaml`。這只負責以正式模式啟動應用並將 `./data` 持久化；它不會建立網域、TLS 憑證或雲端主機。容器只發佈到主機的 `127.0.0.1:8000`，應由同一主機上的 IIS/Nginx/Caddy 等 HTTPS 反向代理轉送，不要直接改成公開的 `0.0.0.0:8000`。

部署前先複製範例並編輯 `.env`：

```powershell
Copy-Item .env.example .env
```

正式模式需產生自己的秘密值（PowerShell）：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

將產生的值填到 `SECRET_KEY`，另產生一組至少 12 字元且不易猜到的 `TEACHER_CODE`，再將 `DEMO_MODE` 設為 `0`。把所需 Gemini、SMTP、LINE、YouTube 欄位填妥；不要提交 `.env`。之後在有 Docker Compose 的正式主機執行：

```powershell
docker compose build
docker compose up -d
docker compose logs --tail 100 app
```

容器以非 root 使用者執行，資料庫、上傳檔及 Whisper 快取放在 `./data` 綁定磁碟。部署主機上要先建立該資料夾並確認容器可寫入。更新時先備份，再建置新映像；不要刪除 `data`。`docker compose down -v` 會刪除持久化資料，切勿當作一般停止指令使用。

目前工作環境沒有 Docker，因此未能在本機建置或啟動此容器；這些部署檔是可審閱的部署骨架，尚未代表正式主機部署完成。

## 備份和還原

在專案根目錄執行：

```powershell
.\.venv\Scripts\python.exe ops\backup_data.py
```

備份位於 `backups/`，包含 SQLite 線上快照與 `data/uploads/`；不包含 `.env` 和 Whisper 模型快取。備份 ZIP 未加密，須存放於受保護位置，建議另存一份到另一個磁碟或校方核准的儲存空間。

還原時先停止服務，再執行：

```powershell
.\.venv\Scripts\python.exe ops\restore_data.py .\backups\langflow-YYYYMMDD-HHMMSS.zip --confirm
```

還原工具會先檢查備份路徑及 SQLite 完整性，並在覆寫資料前建立還原前備份。原有上傳資料夾會保留在 `data/uploads_before_restore_時間`，需要確認恢復結果後再自行清理。模型快取可重新下載。

建議固定排程備份，並定期檢查備份 ZIP 可以開啟、資料庫完整性正常、上傳影片存在。只看到備份檔案不代表已驗證可還原。

## 若需遷移到企畫書架構

請採分階段切換，避免同時重寫功能和搬移資料：

1. 固定現有 API 契約與功能清單，將 SQLite 資料表映射到 MongoDB 文件及關聯識別碼。
2. 先建立 React 前端與 Node.js API 骨架，並保留 FastAPI 版本作為可回復的參照。
3. 逐模組移植登入與權限、課程與名單、影片與逐字稿、問答與對話、觀看進度、管理員和短影音流程。
4. 寫可重複執行的資料遷移工具，搬移使用者、課程、修課名單、影片掛載、索引片段、問題與來源、FAQ、觀看紀錄、通知、回報和短影音版本。
5. 在測試環境比對資料筆數、關聯完整性、權限和 API 回應；備妥舊版資料庫與上傳檔案的回復方式後才切換正式流量。
6. 取得學校部署主機、網域、TLS 憑證及 MongoDB Atlas 專案後，設定 HTTPS、資料庫網路白名單、密鑰管理、監控和排程備份。

### 現有資料模型對照

| SQLite 表 | MongoDB 建議集合／處理 | 遷移注意事項 |
|---|---|---|
| `users` | `users` | email 唯一索引；保留密碼雜湊，不搬明文密碼 |
| `courses`, `enrollments` | `courses`, `enrollments` | 使用者與課程用 ObjectId 參照；保留唯一修課約束與狀態 |
| `videos`, `video_courses`, `segments` | `videos`, `courseVideoLinks`, `segments` | 逐字稿向量片段獨立集合；影片檔與字幕放物件儲存，不放 MongoDB 文件 |
| `questions`, `faqs` | `conversations`, `messages`, `faqs` | 依 `conv` 分組訊息；保留來源片段、拒答狀態與時間 |
| `watch`, `notifications`, `reports` | 同名集合 | 以 user/video 或 user/course 建唯一複合索引；回報截圖放物件儲存 |
| `shorts`, `short_versions`, `discarded_topics` | `shorts`, `shortVersions`, `discardedTopics` | 版本仍需 `(shortId, version)` 唯一索引；保留審核狀態與引用證據 |
| `batches`, `event_log` | `uploadBatches`, `events` | 事件集合可按保留期限清理；避免把無限長事件嵌入單一文件 |
| `resets`, `login_fails`, `line_bind_codes`, `line_accounts`, `line_events` | 同名集合或 `lineAccounts` | reset/bind/event 去重資料設定 TTL 索引；LINE user ID 與網站 user ID 設唯一索引；不得搬移有效重設碼明文 |

建議 Node.js API 使用 TypeScript，分出 auth、courses、media/transcription、retrieval/QA、shorts、admin、integrations 模組；React 逐頁替換前端。第一階段維持既有 URL 與 JSON 欄位，讓前端可以分批切換。向量檢索先以目前相同語意與來源格式作相容層，再選 MongoDB Atlas Vector Search；不能直接假設兩種向量分數門檻相同，需用現有 `eval/` 題庫重新校準。遷移時以 dry-run 輸出各集合筆數、關聯缺漏和檔案清單，正式切換前做雙份備份與回復演練。

目前沒有學校主機、網域或 Atlas 專案的連線資料，因此這份文件完成了遷移與正式部署準備；實際部署和架構轉換仍需相應環境及帳號設定。
