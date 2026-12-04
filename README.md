# PersonalEcho

以 Discord 私訊作為入口的 Python 個人助理。目前提供 Bot 連線、指定使用者限制、基本指令與錯誤處理，尚未串接 AI 或資料庫。

## 環境

- Python 3.12 以上
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- 一個 Discord Bot 與你的 Discord 使用者 ID

## 建立 Discord Bot

1. 前往 [Discord Developer Portal](https://discord.com/developers/applications)，建立 Application。
2. 在 **Bot** 頁面取得 Bot Token（必要時使用 Reset Token）。Token 只放在本機 `.env`，不要傳到聊天或提交 Git。
3. 在 **Installation** 啟用 **Guild Install**，設定 `bot` scope，將 Bot 加到你管理的私人測試伺服器。不需要 Administrator 權限；本版不處理伺服器訊息，也不需要 slash command 註冊。
4. 在 Discord「使用者設定 → 進階」開啟開發者模式，右鍵自己的帳號，複製使用者 ID。
5. 從共同伺服器的成員列表開啟 Bot 個人檔案，開始私訊；若無法私訊，確認伺服器的私訊隱私設定。

本版只訂閱 `dm_messages`，不用啟用 Message Content、Server Members 或 Presence 等 privileged intents。Discord 允許 Bot 讀取與自己的私訊內容，見 [Discord Gateway 文件](https://docs.discord.com/developers/events/gateway#message-content-intent) 與 [discord.py Intents 文件](https://discordpy.readthedocs.io/en/stable/intents.html)。

## 啟動（PowerShell）

在專案根目錄執行：

```powershell
Copy-Item .env.example .env
# 編輯 .env，填入 DISCORD_BOT_TOKEN 和 DISCORD_OWNER_ID
uv sync --locked
uv run python -m personal_echo
```

如果已有 `.env`，直接編輯，勿覆蓋。系統環境變數優先於 `.env`。Token 或使用者 ID 未設定時會拒絕啟動。

看到「PersonalEcho 已上線」後，以指定帳號私訊 Bot：

- `!ping` → `Pong! 🏓`
- `!help` → 指令說明
- 其他訊息（含附件）→ 收到私訊的提示；目前不解析附件或產生 AI 回答

其他帳號、其他 Bot、伺服器頻道與群組私訊會被忽略。程式不保存或主動記錄私訊內容。按 `Ctrl+C` 關閉；程式必須持續執行，Bot 才會在線。

## 結構與擴充位置

```text
personal_echo/
  __main__.py  # 啟動、日誌與登入失敗處理
  config.py    # .env 載入與必填設定驗證
  bot.py       # Discord 事件、私訊權限與回覆邏輯
tests/
  test_bot.py  # 不連線 Discord 的設定與訊息測試
.env.example
pyproject.toml
uv.lock
```

未來的 AI 回覆從 `bot.py` 的 `get_response()` 接入；需要呼叫非同步服務時，再改成 async 並在 `on_message()` await。目前沒有預建多餘的服務層。

## 驗證

```powershell
uv run python -m unittest discover -s tests -v
```

單元測試不需要 Token，亦不會登入 Discord。真實連線請依上述步驟設定後，以私訊 `!ping` 驗證。
