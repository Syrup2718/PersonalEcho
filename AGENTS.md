# PersonalEcho 開發規範

## 專案定位

Python 3.12+ 的 Discord 私訊助理，以 discord.py、uv 與 SQLite 實作。目前提供待辦清單、每日任務、GitHub 新 Issue 訂閱、通知、歡迎卡片及訊息清理，尚未接入 AI。

修改前先讀相關程式、呼叫端與測試，保留使用者已有的修改。以最小完整變更解決需求，不預建未使用的抽象、設定或服務。

## 官方文件

涉及 Discord 行為、元件限制或生命週期時，先核對目前安裝版本及官方文件，不把傳統 Embed 的限制當成整個 Discord 平台的限制。

- [discord.py 官方文件](https://discordpy.readthedocs.io/en/stable/)
- [Cogs](https://discordpy.readthedocs.io/en/stable/ext/commands/cogs.html)
- [Extensions](https://discordpy.readthedocs.io/en/stable/ext/commands/extensions.html)
- [Interactions 與 Components V2](https://discordpy.readthedocs.io/en/stable/interactions/api.html)
- [背景任務](https://discordpy.readthedocs.io/en/stable/ext/tasks/index.html)

官方提供功能組織方式，沒有強制唯一的目錄名稱；以下是本專案採用的分工。

## 架構分工

| 位置 | 責任 |
| --- | --- |
| `src/personalecho/__main__.py` | 載入設定、設定日誌、啟動 Bot |
| `config.py` | `.env` 及環境變數的讀取與驗證 |
| `bot.py` | `commands.Bot`、Extension 載入、Slash 指令同步 |
| `tree.py` | 指令共用權限檢查與錯誤回覆 |
| `cogs/assistant.py` | 私訊回覆、`/help`、`/clear`、常駐主畫面與暫時訊息清理 |
| `cogs/daily.py` | `/daily` 指令群組、每日任務資料庫生命週期 |
| `cogs/todo.py` | `/todo` 指令群組、待辦資料庫生命週期 |
| `cogs/github.py` | `/github` 指令群組、定期檢查與主動通知 |
| `cogs/reminders.py` | 待辦早晨摘要、到期前一天提醒與每日任務提醒的排程 |
| `services/` | GitHub API、SQLite 待辦／每日任務／訂閱資料、訊息清理 |
| `charts/daily.py` | 每日任務週月統計與歷史月曆 PNG 繪製 |
| `views/cards.py` | 共用卡片、淡紫色強調色、進度條 |
| `views/actions.py` | 共用操作／表單按鈕，檢查權限並呼叫既有指令流程 |
| `views/forms.py` | 新增待辦／每日任務／GitHub 訂閱及今日備註表單 |
| `views/assistant/` | 分類說明與歡迎卡片、快捷按鈕 |
| `views/daily/` | 每日任務清單、歷史月曆、週月進度與提醒設定卡片 |
| `views/github/` | 訂閱清單、Issue 通知與取消訂閱選單 |
| `views/todo/` | 待辦清單、截止日設定卡片與表單 |
| `views/settings.py` | 兩種設定卡片的共用權限、鎖與逾時處理 |
| `assets/images/` | 隨套件提供的歡迎圖片 |
| `assets/fonts/` | 圖表中文字型與其授權 |
| `tests/` | 功能、權限、元件資料與 Extension 生命週期測試 |

新增獨立功能時使用 Cog，提供 `async setup(bot)`，並在 `bot.py` 的 `setup_hook()` 明確載入 Extension。不要把新功能塞進共用 CommandTree。

`cogs/` 負責 Discord 指令、`services/` 負責資料與外部服務、`views/` 負責元件、`charts/` 負責圖片繪製。多個畫面屬於同一功能時在 `views/` 內按功能分組；只有單一模組時保留檔案，不預建空資料夾或轉匯出的相容模組。搬移模組時同步更新 import、測試 patch 路徑、靜態資源路徑與文件。

## Discord 寫法

- Slash 指令以 `app_commands.command` 宣告；相關子指令使用 `GroupCog`。
- 說明入口是 `/help`，不新增或恢復 `!help`。既有 `!ping` 由私訊 listener 處理。
- 指令只供設定的 owner 在 Bot 私訊使用；元件回呼也必須經過權限檢查。
- 回覆使用一般訊息，不啟用 `ephemeral`。保留 `AllowedMentions.none()`。
- 耗時指令先 `defer()`，再使用 followup 或更新原回覆；不要重複送出首次 interaction response。
- 同步指令放在 `setup_hook()`。不要在其中直接等待 Gateway ready；需要 ready 的工作由背景任務等待。
- 任務、HTTP session、資料庫由所屬 Cog 管理，在 `cog_unload()` 取消並等待任務、釋放資源。
- 不在可能重複觸發的 `on_ready` 反覆啟動任務或清空訊息。

## 介面與文案

所有介面統一使用 Components V2，回傳 `discord.ui.LayoutView`，以 `view=` 傳送與更新；不混用 `embed=`、`embeds=` 或傳統文字 content。

- `views/cards.py` 的 `card_view()` 建立單一 `Container`；簡短提示使用 `reply_view()`。
- 每則回覆的所有可見內容必須放在同一個 `Container` 內，包含標題、說明、圖片、頁碼、按鈕及下拉選單。選單以 `ActionRow` 放進容器，不放在卡片外。
- 清單、歡迎頁、通知等完整畫面，直接排列 `TextDisplay`、`Separator`、`MediaGallery`、`ActionRow` 等元件，放在對應的 `views/` 模組。
- 歡迎卡片的圖片位於文字上方，同一外框、同一則訊息。
- 常駐待辦與每日卡片頂端各有一張淡紫色 4:1 功能橫幅；歡迎圖保持 3:1。圖片由 `assets/images/` 隨啟動上傳，後續編輯只更新 View、保留既有附件，避免每次翻頁重傳。只在常駐卡片加橫幅，並檢查滿頁時仍不超過元件上限。
- 歡迎卡片的快捷按鈕開啟既有指令功能，不修改或取代橫幅；回呼需檢查 owner 與私訊權限，使用固定 custom ID 與無逾時 View。啟動建立新橫幅，Cog 卸載時停止其 View。
- `/help` 使用分類選單更新同一張卡片，選單有效 3 分鐘、逾時刪除；文案放在 `views/assistant/help.py`，不要在 Cog 重複維護。
- 標題醒目、內容清楚、間距一致。語氣活潑親切但簡短，少量圖示即可，不加多餘裝飾或說明。
- 介面不顯示 Slash 或前綴指令語法，包括歡迎、說明、空狀態、錯誤與頁尾。所有功能提供按鈕、選單或表單入口；指令保留作為額外操作方式與開發文件參考。不得為了隱藏指令而改寫使用者的任務、備註或 GitHub 內容。
- 新增流程使用 Label／TextInput 表單，經既有服務驗證與儲存；共用操作按鈕本身也要檢查 owner／私訊權限，不能只依賴父 View。備註表單保存開啟當日日期，跨日提交必須拒絕。歷史選單包含已停止的每日任務，每頁最多 25 件。
- 待辦與每日清單的資訊順序統一為進度摘要、任務群組、底部功能。任務名稱、期限或備註整合在同一 TextDisplay，任務之間加分隔線；編號保留在內容，按鈕不用重複編號。只有多頁時顯示翻頁控制與頁碼，避免單頁仍出現無效控制項。排版後仍需驗證長文字滿頁的元件與字數上限。
- 所有既有與新增功能優先採圖像化呈現，以簡單清楚為準：趨勢與統計用圖表，完成比例用進度條，狀態用圖示搭配短標籤，操作與外部連結用按鈕或選單。依資訊選擇形式，不把所有文字一律轉成圖片。
- 圖像需保留必要的日期、數字、標籤與替代文字；不能只靠顏色辨識狀態。任務文字、備註、可複製連結與錯誤處理指引保留原生文字，避免圖文重複；短提示不為裝飾額外產圖。
- 整體採淡紫色：卡片強調色共用 `views/cards.py` 的 `ACCENT_COLOUR`，圖表用淺薰衣草底色、深紫文字與紫色進度，不另用綠色通知或完成按鈕。Discord 原生背景與按鈕配色仍由客戶端決定。
- 圖表圖片只保留期間、必要圖例、日期與每日數字；總完成率放在卡片，避免圖片重複標題、摘要或長篇規則說明。
- 保留使用者自訂的歡迎文案與 `ASSISTANT_NAME`；名稱顯示在訊息內，不自動改 Discord 帳號名稱。
- 訂閱清單每頁 5 筆，下拉選單每頁最多 25 筆；注意 Components V2 的總文字及元件數上限。
- 多行文案必須維持「畫面一行、原始碼一行」，不合併成塞滿 `\n` 的單一長字串。

```python
# fmt: off
items = [
    discord.ui.TextDisplay(
        "每天的小習慣，都記在這裡。\n"
        "點選下方按鈕開始。"
    ),
]
# fmt: on
```

Ruff 的格式保護要涵蓋完整陳述式，例如上面的 `items = [...]`；只在 list 內單一元素旁加註解可能無效。保護範圍保持最小。

## 必須保留的行為

- 每次啟動清理 Bot 舊操作訊息，但保留 GitHub Issue 通知，再依序建立歡迎、待辦、每日任務三張常駐卡片；空清單也要顯示。你的訊息與資料保留，重新連線不重建主畫面。
- `/clear` 保留三張主卡片與 GitHub Issue 通知，只清理其他 Bot 訊息；不重設任何資料或發送進度。訊息種類使用 `services/messages.py` 的 Container ID 標記，另保守辨識舊版 Issue 頁尾。
- 常駐清單使用無逾時 View，修改資料後呼叫 `bot.refresh_dashboard()` 更新原訊息，不重發清單。每分鐘補做跨日與資料變動檢查，以資料快照避免無變動時發出編輯請求；主畫面與清理背景任務均在 Cog 卸載時停止。
- Assistant 只追蹤自己在 owner 私訊中建立／更新的暫時訊息：操作結果約 10 秒、互動介面或圖表約 3 分鐘後移除，更新時重設計時；不清理使用者訊息、載入中佔位訊息、常駐卡片或 GitHub 通知。設定卡片可按完成立即關閉，逾時刪除失敗記錄狀態碼，訊息已不存在則忽略。
- 只通知訂閱後新建立的 Issue，排除 PR，不因留言或編輯通知；每 5 分鐘檢查。
- 成功通知後才寫入紀錄；傳送或分頁失敗時保留可重試的進度。
- 取消訂閱接受完整 GitHub URL、`owner/repo`，或透過下拉選單操作。選單 3 分鐘後失效。
- 待辦使用 `data/todos.sqlite3`，新增、完成與刪除須保留固定且不重用的編號；已完成項目仍可查詢。`/clear` 及啟動清理不可刪除待辦資料。
- 待辦截止日使用 ISO 日期，新增時可省略，`/todo deadline` 可修改或清除；舊資料透過 migration 保留。未完成待辦按期限排序，無期限排後；畫面清楚標示明天到期、今天到期與逾期。
- `/todo deadline id` 省略 due 時開啟設定介面，不改資料。清單提供截止日按鈕；設定卡片有今天／明天／一週後／自訂／清除。每日任務清單提供提醒設定入口，設定卡片提供修改時間、啟停及恢復 20:00，恢復時間不得改動啟停狀態。
- 兩種設定卡片共用 `SettingsView`，可按完成關閉、3 分鐘逾時刪除，更新後停止舊 View；彈出表單使用 Modal、Label 與 TextInput，提交時也要檢查 owner、私訊與卡片是否失效，並經服務層驗證。表單本身使用 Discord 原生格式，訊息中的所有控制項仍須放在單一 Container。
- 待辦清單每頁 5 件，操作與翻頁按鈕放在卡片框內，元件回呼必須檢查 owner 權限；常駐清單不逾時，其他清單逾時刪除，資料變更後同步重繪常駐卡片。
- 每日任務使用 `data/daily.sqlite3`，台灣時間 UTC+8 換日；狀態與備註按任務及日期保存，不清空歷史資料。舊卡片跨日後不可寫入紀錄。
- 每日任務每頁 3 件，備註最多 300 字元，完成與備註互不覆蓋；停止重複採停用方式保留歷史，`/clear` 與啟動清理不可刪除這些資料。
- `/daily history` 使用單一任務月曆，只標示真實操作紀錄，缺少紀錄用「—」，不可猜測完成率；預設本月，可切換有紀錄的月份，備註每頁 3 筆保留原生文字。3 分鐘後刪除，切換更新原卡片與附件；歷史查詢不更動資料。
- `/daily progress` 統計本週或本月；分母只計新增當日至停止當日、且不晚於今天的任務次數。沒有適用任務的日期不顯示為失敗。舊資料保留歷史，缺乏起訖日期時從升級日起統計啟用任務，不猜測歷史分母。
- 圖表使用 Pillow 與套件內中文字型在本機產生 PNG；只傳入彙總資料，不包含任務文字或備註。SQLite 查詢留在事件迴圈執行緒，繪圖以 `asyncio.to_thread()` 執行。圖片與切換按鈕仍在單一 Container，切換以附件取代舊圖，不累積附件或新增訊息。
- 訂閱及通知紀錄使用原本的 `data/subscriptions.sqlite3`。變更資料結構時要處理既有資料，不可直接刪除重建。
- 提醒由 `RemindersCog` 每分鐘檢查，先等待 ready 及歡迎卡片初始化；使用台灣時間，每天 08:00 發未完成待辦摘要，前一天提醒併入摘要，之後新增或改成明天到期的項目再補發一次。完成或刪除的待辦不提醒。
- 每日任務預設 20:00 提醒，可用 `/daily reminder` 查看、修改時間及啟停；只發未完成項目，沒有則靜默。設定及發送紀錄存於 `data/reminders.sqlite3`，每頁成功發送後才記錄，失敗只重試未送出的項目；每日去重與設定不能因重啟或 `/clear` 重設。關機錯過排程只補當天，不回補過去日期。
- 不記錄 Token、私訊全文或可能含敏感資料的完整 HTTP 錯誤；日誌保留錯誤類型、狀態碼等必要資訊。

## Python 風格

- 4 空格縮排、雙引號、UTF-8、LF；換行目標為 100 字元。
- 函式與變數用 `snake_case`，類別用 `PascalCase`，常數用 `UPPER_SNAKE_CASE`。
- 正式程式的函式標註參數與回傳型別。跨層型別引用使用 `TYPE_CHECKING`，避免循環 import。
- 自己的 Bot 參數與屬性統一命名為 `bot`；框架既有的 `CommandTree.client` 保持原樣。
- 使用 Ruff 整理 import 與格式，遵守文案區塊的格式保護。
- 不加入只轉呼叫一次的包裝、未使用的選項或不必要的依賴。

## 驗證與交付

在專案根目錄執行：

```powershell
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests -v
```

測試使用 Mock 與暫存資料庫，不依賴真實 Token，也不刪除真實 Discord 訊息。新邏輯補上針對行為的測試；純文字或排版修改不新增只映照實作的測試。

變更功能、設定或啟動方式時更新 README；變更開發規則時更新本檔。回覆應簡短，說明改動、驗證與未實測的部分；不要把離線測試通過說成 Discord 實機驗證完成。
