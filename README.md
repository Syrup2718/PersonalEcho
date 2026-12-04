# PersonalEcho

以 Discord 私訊作為入口的 Python 個人助理。提供指定使用者限制、基本指令、GitHub 新 Issue 訂閱與 Embed 通知，尚未串接 AI。

## 環境

- Python 3.12 以上
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- 一個 Discord Bot 與你的 Discord 使用者 ID

## 建立 Discord Bot

1. 前往 [Discord Developer Portal](https://discord.com/developers/applications)，建立 Application。
2. 在 **Bot** 頁面取得 Bot Token（必要時使用 Reset Token）。Token 只放在本機 `.env`，不要傳到聊天或提交 Git。
3. 在 **Installation** 啟用 **Guild Install**，設定 `bot`、`applications.commands` scopes，透過安裝連結將 Bot 加到你管理的私人測試伺服器。不需要 Administrator 權限；Bot 啟動時會自動同步全域 slash commands。已安裝過的 Bot 如果看不到指令，請用含上述 scopes 的連結重新授權，並稍候或重開 Discord。
4. 在 Discord「使用者設定 → 進階」開啟開發者模式，右鍵自己的帳號，複製使用者 ID。
5. 從共同伺服器的成員列表開啟 Bot 個人檔案，開始私訊；若無法私訊，確認伺服器的私訊隱私設定。

本版只訂閱 `dm_messages`，不用啟用 Message Content、Server Members 或 Presence 等 privileged intents。Discord 允許 Bot 讀取與自己的私訊內容，見 [Discord Gateway 文件](https://docs.discord.com/developers/events/gateway#message-content-intent) 與 [discord.py Intents 文件](https://discordpy.readthedocs.io/en/stable/intents.html)。

## 啟動（PowerShell）

在專案根目錄執行：

```powershell
Copy-Item .env.example .env
# 編輯 .env，填入 DISCORD_BOT_TOKEN 和 DISCORD_OWNER_ID
uv sync --locked
uv run python -m personalecho
```

如果已有 `.env`，直接編輯，勿覆蓋。系統環境變數優先於 `.env`。Token 或使用者 ID 未設定時會拒絕啟動。請從專案根目錄執行，`.env` 與 `data/` 都相對於目前工作目錄。

**每次啟動 Bot 都會自動刪除它在指定使用者私訊中發過的訊息，再送出一張歡迎橫幅。** 包含舊 Issue 通知與舊橫幅，刪除無法還原；你的訊息、訂閱和通知進度會保留。斷線重連不會重做清理。Issue 檢查會等橫幅初始化完成後才開始。

歡迎訊息以圖片在上、文字卡片在下排列，兩者放在同一則訊息。藍紫色小助理橫幅圖位於 `src/personalecho/assets/welcome.png`，隨訊息上傳至 Discord，無需外部圖片網址；執行 `/clear` 時圖片與文字會一起保留。

可在 `.env` 設定助理名稱，重新啟動後套用到歡迎橫幅、一般回覆與 Issue 通知：

```dotenv
ASSISTANT_NAME=小藍
```

名稱可使用中文，最多 32 個字元，不可換行；未填時使用 `PersonalEcho`。此設定改變訊息中的助理稱呼，不會修改 Discord 帳號本身的名稱。文案採活潑、簡短的口吻，例如「嗨，我是小藍，你的私人小助理！」與「交給我盯著！」。

看到「PersonalEcho 已上線」後，以指定帳號私訊 Bot：

- `!ping` → 連線正常
- `!help` → 指令說明
- `/github add repo:https://github.com/owner/repo` → 訂閱新 Issue
- `/github list` → 查詢訂閱
- `/github remove repo:https://github.com/owner/repo` → 取消訂閱
- `/github remove repo:owner/repo` → 使用簡短名稱取消訂閱
- `/github remove` → 展開下拉選單，點選要取消的訂閱
- `/clear` → 清除目前私訊中 Bot 發出的歷史訊息，保留你的訊息與訂閱設定
- 其他訊息（含附件）→ 收到私訊的提示；目前不解析附件或產生 AI 回答

指令回覆、一般私訊回覆及新 Issue 通知都使用 Embed；指令使用一般訊息回覆，不顯示「只有你能看見」。介面以清楚標題、少量圖示與一致配色呈現，提示只保留結果和下一步操作。訂閱清單每頁顯示 10 個項目，附專案與 Issues 連結、總數與頁碼。Issue 通知以標題為主，附專案、編號、作者與最多 800 字元摘要。其他帳號、其他 Bot、伺服器頻道與群組私訊無法使用。程式不保存或主動記錄私訊內容。按 `Ctrl+C` 關閉；程式必須持續執行，Bot 才會在線。

## GitHub 訂閱行為

`/clear` 會逐則刪除指令執行前 Bot 發出的訊息，包含回覆、Issue 通知與舊選單，**保留目前的歡迎橫幅**；執行後的新訊息不受影響。訊息多時需要等待，請保持 Bot 執行。完成提示會在 10 秒後移除。若中途失敗會顯示已刪除數量，可以重新執行繼續清理。清除訊息不會重設訂閱或通知進度，因此舊 Issue 不會重新通知。刪除後無法還原。此功能只限指定使用者在 Bot 私訊中使用。橫幅是一般 Embed，會隨對話捲動；你的舊訊息仍可能位於它之前。

- 只通知**訂閱後新建立的 Issue**，不通知 PR、舊 Issue 的留言或編輯。訂閱時不補發歷史 Issue。
- 每 5 分鐘檢查一次。通知包含 Issue 編號、標題、作者、內容摘要與原始連結。
- 訂閱與傳送進度保存在 `data/subscriptions.sqlite3`，重啟後保留；此資料屬於目前設定的個人助理使用者，請保留備份，勿與他人共用。`data/` 已加入 Git 忽略。
- GitHub 或 Discord 暫時失敗時，下輪會重試；Bot 關閉期間的新 Issue 也會在恢復後檢查。若 Issue 在檢查前遭刪除或無法存取，無法補發。
- 已成功記錄的通知不會重發；若程式恰好在送出通知後、寫入紀錄前當機，可能重複一則通知。
- 多個新 Issue 會逐則發送。取消訂閱後不再檢查，重新訂閱則從當下開始。
- 取消訂閱選單有效時間為 3 分鐘，選取後立即取消；逾時或重啟 Bot 後請重新執行指令。每個選單最多 25 個項目，超過時會分頁發送；長名稱以 repo 為選項標題、owner 為說明。

可在 `.env` 加入 `GITHUB_TOKEN`（選填），重新啟動後生效：

```dotenv
GITHUB_TOKEN=
```

沒有 Token 時只能讀公開 Repository，GitHub 一般限制為每 IP 每小時 60 次請求；每個 Repository 每小時至少約 12 次，查詢分頁和新增訂閱也會消耗額度，建議長期使用時設定 Token。使用 fine-grained token 讀私有 Repository 時，選取需要的 Repository 並授予 **Issues: Read-only**（Metadata 唯讀權限隨 Token 提供）。Token 不會經由 Discord 接收或顯示。遇到限流會暫停請求，恢復後重試。參考 [GitHub API 限流文件](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) 與 [Repository Issues API](https://docs.github.com/en/rest/issues/issues#list-repository-issues)。

## 結構與擴充位置

```text
src/
  personalecho/
    __init__.py
    __main__.py  # 啟動、日誌與登入失敗處理
    config.py    # .env 載入與必填設定驗證
    bot.py       # Discord 事件、私訊權限與回覆邏輯
    chat.py      # 啟動與 /clear 共用的訊息清理
    github.py    # GitHub API、SQLite 訂閱與通知進度
    github_commands.py # Slash 指令與取消訂閱選單
    ui.py        # 共用 Embed 樣式與 Issue 通知
    assets/
      welcome.png # 歡迎橫幅圖片
tests/
  test_bot.py  # 不連線 Discord 的設定與訊息測試
  test_github.py # 訂閱、分頁、去重、錯誤重試與 slash commands
  test_chat_commands.py # 訊息清理與權限驗證
data/          # 執行時建立，請勿提交 Git
.env.example
pyproject.toml
uv.lock
```

結構採用 Python Packaging User Guide 說明的 [src layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)，套件名 `personalecho` 使用 [PEP 8](https://peps.python.org/pep-0008/#package-and-module-names) 建議的全小寫。`uv sync` 會以 editable 模式安裝套件，執行時無須手動設定 `PYTHONPATH`。舊版的 `python -m personal_echo` 請改用 `python -m personalecho`。

未來的 AI 回覆從 `bot.py` 的 `get_response()` 接入；需要呼叫非同步服務時，再改成 async 並在 `on_message()` await。目前沒有預建多餘的服務層。

## 驗證

```powershell
uv run python -m unittest discover -s tests -v
```

單元測試不需要 Token，亦不會登入 Discord。真實連線請依上述步驟設定後，以私訊 `!ping`、`/github add` 與 `/github list` 驗證。在你可操作的測試 Repository 新增 Issue，等待下輪檢查，確認收到 Embed 通知，再使用 `/github remove` 取消。
