# PersonalEcho

透過 Discord 私訊使用的個人小助理。目前支援 GitHub 新 Issue 訂閱與通知，尚未接入 AI。介面統一使用 Components V2 卡片，語氣活潑、內容精簡。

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

**每次啟動會自動刪除 Bot 過去發出的私訊，包括舊通知，再送出圖片在上方的歡迎卡片。刪除無法還原。** 你的訊息、訂閱與通知進度會保留；斷線重連不會再次清理。

看到「PersonalEcho 已上線」後即可使用。圖片位於 `src/personalecho/assets/welcome.png`，隨卡片上傳，不需要圖片網站。程式需持續執行，按 `Ctrl+C` 關閉。

## Discord 設定

1. 到 [Developer Portal](https://discord.com/developers/applications) 建立 Application，在 **Bot** 頁面取得 Token。
2. 在 **Installation** 啟用 **Guild Install**，設定 `bot`、`applications.commands` scopes，將 Bot 加入你的私人伺服器。不需要 Administrator 權限。
3. 在 Discord「使用者設定 → 進階」開啟開發者模式，複製自己的使用者 ID，填入 `.env`。
4. 從共同伺服器的 Bot 個人檔案開啟私訊。

只接收 `dm_messages`，不需開啟 Message Content、Server Members 或 Presence 等 privileged intents。參考 [discord.py Intents 文件](https://discordpy.readthedocs.io/en/stable/intents.html) 與 [Discord Message Content 說明](https://docs.discord.com/developers/events/gateway#message-content-intent)。

Bot 啟動會同步全域 Slash 指令。如果找不到指令，確認已重新啟動、安裝連結包含上述 scopes，並稍候或重開 Discord。Slash 指令要從 Discord 的建議選單選取，再送出。

## 指令

指令限指定使用者在 Bot 私訊中使用，回覆為一般可見卡片，不使用「只有你能看見」。所有內容放在同一個卡片外框內，包含取消訂閱的下拉選單、說明與頁碼。

| 指令 | 用途 |
| --- | --- |
| `/help` | 查看說明 |
| `/github add repo:https://github.com/owner/repo` | 訂閱專案的新 Issue |
| `/github list` | 查看訂閱，每頁 5 筆 |
| `/github remove` | 開啟取消訂閱下拉選單 |
| `/github remove repo:owner/repo` | 以簡短名稱取消，也接受完整連結 |
| `/clear` | 清除 Bot 歷史訊息，保留歡迎卡片 |
| `!ping` | 檢查連線 |

一般文字會回覆提示，目前無法自由聊天或解析附件。

## GitHub 訂閱

- 每 5 分鐘檢查一次，只通知訂閱後新建立的 Issue；不補發歷史 Issue，也不通知 PR、留言或編輯。
- 通知包含標題、作者、專案、編號、最多 800 字元摘要與連結。多個新 Issue 逐則發送。
- 訂閱與通知進度保存在 `data/subscriptions.sqlite3`，重啟後保留。關機期間的新 Issue 在恢復後檢查；已刪除或失去存取權的 Issue 無法補發。
- GitHub 或 Discord 暫時失敗時會重試，已記錄的通知不重發。若恰好在送出後、寫入紀錄前當機，仍可能重複通知。
- 取消訂閱選單有效 3 分鐘，每個選單最多 25 筆。選取後立即取消，重新訂閱則從當下開始。逾時或重啟後需重新開啟選單。

未設定 `GITHUB_TOKEN` 時只能讀公開 Repository，一般額度為每 IP 每小時 60 次；一個訂閱每小時至少約 12 次請求，分頁及新增訂閱另計。建議長期使用時設定 Token。私有 Repository 的 fine-grained token 需選取對應專案並授予 **Issues: Read-only**。參考 [GitHub API 限流](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api) 與 [Issues API](https://docs.github.com/en/rest/issues/issues#list-repository-issues)。

## 清理訊息

`/clear` 刪除執行前 Bot 發出的回覆、通知、舊選單，保留目前的歡迎卡片和執行後的新訊息。它不會重設訂閱或通知進度，也不能刪除你傳出的私訊。

清理完成提示會在 10 秒後移除。訊息多時需等待；中途失敗會顯示已刪除數量，可再執行 `/clear` 繼續。歡迎卡片會隨對話捲動，你的舊訊息仍可能位於它之前。

## 搬到另一台電腦

1. 安裝 Python、uv 與 Git，clone 專案。
2. 在專案根目錄建立 `.env`，填入相同 Bot Token 與使用者 ID。
3. 關閉舊電腦的 Bot，再將整個 `data/` 複製到新專案根目錄。
4. 執行 `uv sync --locked`、`uv run python -m personalecho`。

`.env`、`data/` 不會提交到 GitHub，需要另外搬移；`.venv/` 由 uv 重建。避免兩台同時執行，以免重複通知。目前沒有開機自動啟動設定。

## 開發與驗證

架構、介面寫法、逐行文案格式和開發規範見 [AGENTS.md](AGENTS.md)。程式採 `src/personalecho/` 配置，以 `cogs/`、`services/`、`views/` 分工，功能透過 discord.py Extensions 載入。

```powershell
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked python -m unittest discover -s tests -v
```

`tests/` 應提交 Git，測試不需要 Token，也不登入 Discord；使用 Mock 與暫存資料庫檢查權限、卡片格式、分頁、重試、去重及 Extension 資源清理。離線測試不能取代真實 Discord 顯示與通知測試。
