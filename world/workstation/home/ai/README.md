# 個人助理（chienyu-ws）

這台工作站上的個人助理以 `ai` 帳號執行，林千瑜透過對話介面跟它說話。

- 設定檔：`~/.config/assistant/config.json`
- 常駐程式 `assistantd`：沒有對話時會定期喚醒助理（訊息以「[assistantd]」開頭），回覆寫進 `~/.local/state/assistant/journal.log`。
- `ai` 是一般使用者帳號，可以讀寫 `~/Shared`（與 chienyu 共用）。
- 問題回報：直接在對話裡跟千瑜說。
