# PersonalEcho

透過 Discord 私訊使用的個人小助理。目前支援待辦、每日任務、GitHub 新 Issue 訂閱與通知，尚未接入 AI。介面統一使用 Components V2 卡片與淡紫色風格，語氣活潑、內容精簡。

## 快速啟動

需要 Python 3.12 以上、[uv](https://docs.astral.sh/uv/getting-started/installation/)，以及 Discord Bot Token。

在專案根目錄執行：

```powershell
# 已有 .env 時不要覆蓋
Copy-Item .env.example .env
# 編輯 .env 後執行
uv sync --locked
uv run python -m personalecho
```

設定範例：

```dotenv
DISCORD_BOT_TOKEN=你的BotToken
DISCORD_OWNER_ID=你的Discord使用者ID
ASSISTANT_NAME=小藍
GITHUB_TOKEN=
```

| 設定 | 用途 |
| --- | --- |
| `DISCORD_BOT_TOKEN` | 必填，Bot 登入憑證 |
| `DISCORD_OWNER_ID` | 必填，唯一可操作助理的使用者 ID |
| `ASSISTANT_NAME` | 選填，預設 `PersonalEcho`；最多 32 個可顯示字元，不可換行 |
| `GITHUB_TOKEN` | 選填，提高 API 額度，並讀取授權的私有 Repository |

環境變數優先於 `.env`，設定變更後需重新啟動。助理名稱套用於卡片及訊息內容，不修改 Discord 帳號名稱。Token 不要提交 Git 或貼到聊天中。

**每次啟動會清理 Bot 舊操作訊息，保留 GitHub Issue 通知，再依序顯示「歡迎 → 待辦 → 每日任務」三張常駐卡片。清理無法還原。** 你的訊息與所有任務、訂閱資料都保留；斷線重連不會重新建立主畫面。

看到「PersonalEcho 已上線」後即可使用。圖片位於 `src/personalecho/assets/images/welcome.png`，隨卡片上傳，不需要圖片網站。程式需持續執行，按 `Ctrl+C` 關閉。

## Discord 設定

1. 到 [Developer Portal](https://discord.com/developers/applications) 建立 Application，在 **Bot** 頁面取得 Token。
2. 在 **Installation** 啟用 **Guild Install**，設定 `bot`、`applications.commands` scopes，將 Bot 加入你的私人伺服器。不需要 Administrator 權限。
3. 在 Discord「使用者設定 → 進階」開啟開發者模式，複製自己的使用者 ID，填入 `.env`。
4. 從共同伺服器的 Bot 個人檔案開啟私訊。

只接收 `dm_messages`，不需開啟 Message Content、Server Members 或 Presence 等 privileged intents。參考 [discord.py Intents 文件](https://discordpy.readthedocs.io/en/stable/intents.html) 與 [Discord Message Content 說明](https://docs.discord.com/developers/events/gateway#message-content-intent)。

Bot 啟動會同步全域 Slash 指令。如果找不到指令，確認已重新啟動、安裝連結包含上述 scopes，並稍候或重開 Discord。Slash 指令要從 Discord 的建議選單選取，再送出。

## 指令

指令限指定使用者在 Bot 私訊中使用，回覆為一般可見卡片，不使用「只有你能看見」。所有內容放在同一個卡片外框內，包含取消訂閱的下拉選單、說明與頁碼。

所有功能優先以簡單清楚的圖像化介面呈現：待辦與每日任務顯示進度條，週月統計使用圖表，GitHub 提供直接開啟專案與 Issue 的按鈕，說明依圖示分類。必要文字保留為可閱讀、複製的原生內容；簡短成功或錯誤提示不額外產圖。後續新增功能遵循同一原則。

日常使用只要點選卡片，不必記指令：

- 歡迎卡片：前往清單、進度圖、說明、GitHub 訂閱管理，以及清理訊息。
- 待辦卡片：「新增待辦」開啟內容與截止日表單；每件待辦可完成、改截止日或刪除。
- 每日任務卡片：「新增任務」開啟表單；每件任務可勾選、寫今日備註、查看紀錄或停止重複。底部可查看進度圖、設定提醒、選擇歷史任務。
- GitHub 管理：用表單新增專案，以選單取消訂閱。說明頁依分類提供操作按鈕，不列出指令語法。

畫面中的空狀態、提示與錯誤也不顯示指令；下表是仍可使用的額外文字指令。

| 指令 | 用途 |
| --- | --- |
| `/help` | 透過分類選單查看說明 |
| `/todo add text:完成專案文件` | 新增待辦 |
| `/todo add text:交件 due:2026-12-10` | 新增待辦並設定截止日 |
| `/todo deadline id:1` | 開啟截止日設定卡片 |
| `/todo deadline id:1 due:2026-12-12` | 直接修改截止日，再顯示設定卡片 |
| `/todo list` | 查看待辦，也能用框內按鈕完成或刪除 |
| `/todo done id:1` | 將指定編號標記為完成 |
| `/todo remove id:1` | 刪除指定編號的待辦 |
| `/daily add text:每天閱讀` | 新增每天重複的任務 |
| `/daily list` | 查看今天的任務，框內按鈕可勾選或取消勾選 |
| `/daily done id:1` | 標記今天完成 |
| `/daily note id:1 text:讀到第20頁` | 寫入今日備註；不填 text 則清除今日備註 |
| `/daily history id:1` | 查看單一任務的歷史月曆與備註，可切換月份 |
| `/daily progress` | 查看本週完成率與長條圖，卡片內可切換本月 |
| `/daily progress period:本月` | 查看本月的完成率與月曆熱度圖 |
| `/daily remove id:1` | 停止每日重複，保留歷史紀錄 |
| `/daily reminder` | 開啟提醒設定卡片，預設 20:00 |
| `/daily reminder time:21:30` | 自訂每日任務提醒時間（台灣時間） |
| `/daily reminder enabled:False` | 暫停每日任務提醒；True 重新啟用 |
| `/github add repo:https://github.com/owner/repo` | 訂閱專案的新 Issue |
| `/github list` | 查看訂閱，每頁 5 筆 |
| `/github remove` | 開啟取消訂閱下拉選單 |
| `/github remove repo:owner/repo` | 以簡短名稱取消，也接受完整連結 |
| `/clear` | 清除暫時訊息，保留三張主卡片與 GitHub 通知 |
| `!ping` | 檢查連線 |

一般文字會回覆提示，目前無法自由聊天或解析附件。

歡迎卡片內有「待辦、每日任務、進度圖、說明、GitHub 訂閱、清理訊息」按鈕，點擊會開啟對應功能，保留原本的歡迎橫幅。按鈕在 Bot 本次執行期間可持續使用，重新啟動會換成新的橫幅。

歡迎卡片下方固定顯示待辦與每日任務，空清單也保留卡片。每張清單可在原地翻頁，操作或指令修改資料後同步更新主畫面；每分鐘也會檢查跨日與資料變動，內容相同時不重複編輯。`/todo list`、`/daily list` 在主畫面存在時提供跳轉連結，不另外發一份清單。

待辦與每日任務卡片頂部分別使用淡紫色清單、日曆橫幅，圖片與內容都在同一個外框內。Welcome 保持 3:1，兩張功能橫幅使用較扁的 4:1，保留閱讀清單的空間。圖片位於 `src/personalecho/assets/images/todo.png`、`daily.png`，啟動時上傳一次，後續更新保留原附件。另行送出的提醒卡片不重複放橫幅。

清單採「進度摘要 → 任務與備註／期限 → 對應操作 → 底部功能」排列，任務之間以分隔線區分。按鈕使用簡短標籤，編號保留在任務內容；只有超過一頁時才顯示翻頁鍵與頁碼。

主卡片沒有 3 分鐘操作限制。設定、說明、圖表與其他暫時介面約 3 分鐘後自動刪除；簡短操作結果約 10 秒後刪除。設定卡片可按「完成」立即關閉。GitHub 通知不自動刪除，連重新啟動與 `/clear` 都會保留。Discord 依時間排列訊息，這些卡片不會黏在視窗頂部；你的舊訊息或保留的舊通知可能位於新主畫面之前。

「說明」先顯示功能總覽，使用分類選單查看功能簡介與對應操作按鈕。約 3 分鐘後自動移除，可從歡迎卡片重新開啟。

## 待辦清單

點「新增待辦」填寫內容與選填的截止日，任務會直接出現在常駐清單。每件待辦有固定編號，卡片內可直接按「完成」、「截止日」或「刪除」，也保留對應的 Slash 指令。

- 每件內容最多 200 個字元，不接受空白或換行。
- 未完成項目排在前面，再按截止日排序，沒有期限的項目排在後面；已完成項目保留並顯示勾選與刪除線，完成按鈕會停用。
- 每頁 5 件，標題、內容、按鈕與頁碼都在同一個框內。「完成／截止日／刪除」可直接點選；常駐清單可翻頁且不逾時，另行送出的提醒清單約 3 分鐘後移除。
- 按鈕或指令修改後，常駐清單同步刷新；其他暫時清單不會全部自動刷新。
- 資料保存在 `data/todos.sqlite3`，重啟或 `/clear` 都不會刪掉待辦。刪除待辦會永久移除該項目，編號不重複使用。

截止日使用 `YYYY-MM-DD`，以台灣日期整天計算。清單會標示「明天到期、今天到期、已逾期」；可保留沒有期限的待辦。舊資料會自動補上空白截止日，既有編號與完成狀態保留。

點選待辦旁的「截止日」，或使用 `/todo deadline id:1`，會開啟獨立設定卡片，顯示目前日期並提供「今天、明天、一週後、自訂日期、清除」。自訂日期使用彈出表單，留空也能清除；未填 `due` 的指令只開啟介面，不再清除日期。

每日任務清單的「提醒設定」或 `/daily reminder` 會開啟時間與啟停設定卡片，可點「修改時間」填表單、暫停／啟用，或恢復預設 20:00。恢復預設時間不改變啟停狀態。兩種設定都立即保存並更新卡片，截止日也同步到常駐待辦；可按「完成」關閉，逾時自動移除。已開啟的表單不能覆寫失效卡片的設定。

### 待辦與每日任務提醒

- **每天 08:00**：私訊一次所有未完成待辦，依期限排序，明天到期的待辦會特別標示，作為截止前一天的提醒。沒有待辦也會送一則簡短提示。
- **前一天補提醒**：08:00 清單送出後，若新增或修改成「明天到期」的待辦，下次檢查會補發一次。已在早晨清單提醒過的不另外重複通知；已完成或刪除的待辦不提醒。
- **每日任務預設 20:00**：只提醒今天仍未完成的每日任務；全部完成或沒有每日任務時不發訊息。可用 `/daily reminder time:21:30` 修改時間，也能用 `enabled:False` 暫停。省略所有參數只查看設定。
- 所有時間使用台灣時間 UTC+8，背景每分鐘檢查一次，發送時間可能稍有延遲。提醒沿用淡紫色任務卡片，可以直接完成或操作；卡片按鈕有效 3 分鐘。
- Bot 必須持續執行才會提醒。當天錯過排程，恢復後會補發當天尚未送出的提醒，不補發過去日期；每日任務跨日後以新的一天計算。如果將提醒時間改成今天已過的時間，當天尚未提醒時會補發，當天已提醒則不重發。
- 提醒設定及發送紀錄保存於 `data/reminders.sqlite3`，重啟與 `/clear` 不重設。多頁清單每頁成功送出後記錄進度，失敗時重試未成功的項目；若剛好在發送成功但尚未寫入紀錄時當機，仍可能重複。啟動清理仍會刪除先前提醒訊息，已送出的提醒不因清理而重發。

## 每日任務

`/todo` 記錄一次性的待辦，`/daily` 記錄每天都要做的事；兩者編號各自獨立。

```text
/daily add text:每天閱讀
/daily list
/daily note id:1 text:今天讀到第20頁
/daily done id:1
/daily history id:1
```

- 以台灣時間（UTC+8）每天午夜換日，今天的勾選與備註不沿用到隔天。資料按日期保存，不依賴午夜時 Bot 是否開機。
- 任務內容最多 200 個字元；今日備註最多 300 個字元，可隨時覆寫，省略 `text` 可清除今天的備註。備註不會因勾選或取消勾選而消失。
- 每件每日任務的「備註」會開啟今日進度表單，留空清除；「紀錄」直接開啟該任務的歷史月曆，「停止」結束每日重複並保留歷史。底部「歷史紀錄」可選擇所有任務，包含已停止的項目，每頁最多 25 件。
- 清單每頁 3 件，任務、備註、按鈕和頁碼全部放在框內。勾選後可再按「取消勾選」；常駐卡片可翻頁且不逾時，另行發出的提醒清單約 3 分鐘後移除。
- 常駐卡片在午夜後的下一次檢查刷新成今天的任務；若先點到昨日狀態，只刷新畫面，不把該次點擊寫進新日期。其他暫時清單仍不可跨日修改，也不會全部自動刷新。
- `/daily history` 顯示單一任務本月的淡紫色月曆；可用「較早／較新月份」切換有紀錄的月份（略過沒有操作紀錄的月份），停止的任務也可查看。日期標示完成、未完成或「— 無操作紀錄」，不把沒有紀錄猜成失敗。
- 歷史備註保留為月曆下方的原生文字，每頁 3 筆、日期倒序，可在同一卡片翻頁。月份與備註切換按鈕有效 3 分鐘；畫面是查詢當下的紀錄，重新執行指令可刷新。
- `/daily remove` 停止每日重複，保留過去的完成與備註紀錄，仍可用 `/daily history` 查詢。重新新增會取得新的編號。
- 資料存於 `data/daily.sqlite3`，重啟及 `/clear` 都會保留。不在午夜推送清單，依 `/daily reminder` 的設定發送每日提醒。

### 週月進度圖表

用 `/daily progress` 查看本週（週一至週日），或選擇 `period:本月` 查看月曆熱度圖。卡片內的「本週／本月」按鈕直接切換同一則訊息，圖片與數字一起更新，不另外洗版。按鈕有效 3 分鐘，重新執行指令即可取得最新進度；已發出的圖表不會隨勾選自動更新。

每日任務卡片框內的「📊 進度圖」按鈕可直接開啟本週圖表，與「提醒設定」放在同一列；原本的任務卡片會保留。

圖片只保留期間、圖例、日期與每日完成數；整體完成率顯示於卡片，不在圖內重複放摘要或說明段落。

卡片強調色統一為淡紫色，圖表採淺薰衣草背景、深紫文字與紫色進度。Discord 卡片底色、按鈕和表情符號仍使用客戶端原生樣式。

- 完成率 = 已勾選次數 ÷ 截至今天應完成次數；一次代表一件任務在一天的狀態。備註不代表完成，取消勾選會反映在下次查詢。
- 依台灣日期計算，只計任務新增當日起至停止當日（含當日）的日期；新增前、停止後及未來日期不計入分母。停止的任務仍保留先前的統計。
- 沒有適用任務的日期顯示「—」，不視為 0% 失敗。Bot 關機期間的適用日期仍計入；目前不能補登過去的完成狀態。
- 舊版資料沒有新增與停止日期，升級時保留所有歷史及備註，並從升級當日開始統計原本仍啟用的任務；舊版已停止的任務僅保留歷史查詢，不猜測過去完成率。卡片會顯示統計起點。

圖片由 Pillow 在本機產生，再作為 Discord 附件傳送，不需要圖片網站或 AI 服務。中文使用隨套件提供的 Noto Sans TC，授權見 `src/personalecho/assets/fonts/OFL.txt`，搬到另一台電腦無須另外裝字型。

## GitHub 訂閱

- 每 5 分鐘檢查一次，只通知訂閱後新建立的 Issue；不補發歷史 Issue，也不通知 PR、留言或編輯。
- 通知依序顯示專案名稱、標籤、醒目的 Issue 標題與編號、作者與建立時間，以及最多 800 字元的內文預覽。標籤最多顯示 8 個，超過時標示剩餘數量；長內文以省略號與提示標示，沒有內文時顯示簡短說明。底部按鈕可開啟 Issue 或專案 Issues 清單，多個新 Issue 逐則發送。
- 訂閱與通知進度保存在 `data/subscriptions.sqlite3`，重啟後保留。關機期間的新 Issue 在恢復後檢查；已刪除或失去存取權的 Issue 無法補發。
- GitHub 或 Discord 暫時失敗時會重試，已記錄的通知不重發。若恰好在送出後、寫入紀錄前當機，仍可能重複通知。
- 取消訂閱選單有效 3 分鐘，每個選單最多 25 筆。選取後立即取消，重新訂閱則從當下開始。逾時或重啟後需重新開啟選單。

未設定 `GITHUB_TOKEN` 時只能讀公開 Repository，一般額度為每 IP 每小時 60 次；一個訂閱每小時至少約 12 次請求，分頁及新增訂閱另計。建議長期使用時設定 Token。私有 Repository 的 fine-grained token 需選取對應專案並授予 **Issues: Read-only**。參考 [GitHub API 限流](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) 與 [Issues API](https://docs.github.com/en/rest/issues/issues#list-repository-issues)。

## 清理訊息

`/clear` 刪除執行前 Bot 發出的暫時回覆、提醒和舊選單，保留三張主卡片、GitHub Issue 通知和執行後的新訊息。它不刪除待辦或每日任務紀錄、不重設發送進度，也不能刪除你傳出的私訊。

清理完成提示會在 10 秒後移除。訊息多時需等待；中途失敗會顯示已刪除數量，可再執行 `/clear` 繼續。歡迎卡片會隨對話捲動，你的舊訊息仍可能位於它之前。

## 搬到另一台電腦

1. 安裝 Python、uv 與 Git，clone 專案。
2. 在專案根目錄建立 `.env`，填入相同 Bot Token 與使用者 ID。
3. 關閉舊電腦的 Bot，再將整個 `data/` 複製到新專案根目錄。
4. 執行 `uv sync --locked`、`uv run python -m personalecho`。

`.env`、`data/` 不會提交到 GitHub，需要另外搬移；`.venv/` 由 uv 重建。避免兩台同時執行，以免重複通知。目前沒有開機自動啟動設定。

## 開發與驗證

架構、介面寫法、逐行文案格式和開發規範見 [AGENTS.md](AGENTS.md)。程式採 `src/personalecho/` 配置，功能透過 discord.py Extensions 載入。

```text
src/personalecho/
├── __main__.py          # 啟動入口
├── bot.py               # Bot 與 Extension 載入
├── config.py            # 設定讀取
├── tree.py              # 權限與錯誤處理
├── cogs/                # assistant、daily、github、todo 指令
├── services/            # API、SQLite 與訊息清理
├── charts/
│   └── daily.py         # 週月圖表、歷史月曆
├── views/
│   ├── cards.py         # 共用卡片與進度條
│   ├── actions.py       # 共用操作／表單按鈕
│   ├── forms.py         # 新增與備註表單
│   ├── settings.py      # 設定卡片共用權限與逾時處理
│   ├── todo/            # list.py、deadline.py
│   ├── assistant/       # help.py、welcome.py
│   ├── daily/           # 清單、歷史月曆、進度、提醒設定、歷史選單
│   └── github/          # cards.py、remove.py
└── assets/
    ├── images/          # welcome.png
    └── fonts/           # NotoSansTC.ttf、OFL.txt

tests/                   # 測試與共用輔助函式
data/                    # 本機資料庫，不提交 Git
```

同一功能的畫面集中在一起；繪圖與資料服務分開。啟動指令仍是 `uv run python -m personalecho`，資料庫仍使用專案根目錄的 `data/`。

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests -v
```

`tests/` 應提交 Git，測試不需要 Token，也不登入 Discord；使用 Mock 與暫存資料庫檢查權限、卡片格式、分頁、重試、去重及 Extension 資源清理。離線測試不能取代真實 Discord 顯示與通知測試。
