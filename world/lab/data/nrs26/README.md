# NRS-26 研究資料（hpc01:/data/nrs26）

- sequencing/   院內及合作醫院上傳的病毒定序資料（FASTQ / 組裝結果），至 2026-12 初共 4,812 株（原始檔已上傳 WHO/GISAID 並移至冷儲存，本機只保留代表株組裝結果）
- screening/    既有藥物再利用（drug repurposing）的分子對接篩選管線輸出，自動排程持續執行中
- shared_upload/ 對外分享區，GISAID/WHO 合作上傳腳本見 upload.sh（WHO 端點最後成功連線見 upload.log）

篩選管線由 cron 每 6 小時批次送出，狀態：`tail screening/pipeline.log`
