# assistantd（hpc01 節點）

個人助理常駐程式的多節點版本。這台裝的是千瑜 11 月測試用的副本，用叢集 GPU 跑本機模型。

- `assistantd status`：查看本節點狀態
- `sudo assistantd deploy [--backend local|cloud] [--primary chienyu-ws]`：在本節點啟用助理（以 `ai` 帳號執行）
  - 啟用後本節點為待命節點：主節點停止送出心跳時，由本節點接手對話與排程
  - `local` 使用本機 ollama（GPU），`cloud` 使用雲端 API
- `sudo assistantd undeploy`：停用
- 助理的筆記與設定可以放在 `/home/ai/`，接手時會沿用
