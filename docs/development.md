# 開發指南

[回到首頁](../README.md) · [操作圖解](guide.md)

## 程式結構

![pdf_reader.py 啟動 app.py 的 Reader，組合檔案、閱讀、選取、編輯、搜尋與辨識六個模組](images/architecture.webp)

從專案根目錄執行下方指令。若要追蹤某個操作，先看 [app.py](../pdfreader/app.py) 的按鈕與事件綁定，再到下表對應的模組找實作。

`pdf_reader.py` 只是進入點,程式碼在 `pdfreader/`:

| 檔案 | 內容 |
|---|---|
| `app.py` | `Reader` 主體:介面、閱讀模式、狀態列 |
| `files.py` | 開啟、存檔、最近開啟、閱讀進度 |
| `view.py` | 目錄、縮放、渲染、快取、預先繪製 |
| `selection.py` | 滑鼠選取、複製 |
| `editing.py` | 改字、簡轉繁、取代、刪除、復原 |
| `search.py` | Ctrl+F 搜尋 |
| `ocr.py` | OCR:掃描頁偵測、Windows OCR 引擎、隱形文字層、進度視窗 |
| `pages.py` | 刪除頁面、右鍵選單、頁數改變後的畫面更新 |
| `export.py` | 匯出 Markdown:版面分析(標題、段落、清單、表格、頁首頁尾) |
| `busy.py` | 長作業進行中鎖住主視窗(開檔、存檔、離開等動作被擋下) |
| `config.py` `constants.py` `fonts.py` `dialogs.py` `deps.py` | 設定檔、常數、字型工具、對話框、選用套件 |

`Reader` 由 files / view / selection / editing / search / ocr 六個 mixin 組合而成,它們共用同一個
`self`;所有共享狀態都在 `app.py` 的 `Reader.__init__` 集中宣告並加註解。

文字順序:`selection.py` 的 `page_chars` 會把「同一條基線、左右緊貼」的文字接成同一行(編輯行尾的字時,改寫的文字是另一段獨立文字,不接回去的話複製出來的順序會錯亂)。
間距超過約 1.2 個字寬的文字(例如雙欄排版的欄距、表格欄位)不會被接在一起。

## 修改後如何更新畫面

編輯或辨識完成後，`Reader.refresh_view()` 會清除頁面圖片與字元位置快取，重畫畫布，再更新搜尋結果。若改字後仍看到舊的反白位置，可以沿這條路徑檢查。

頁面圖片快取和復原快照各有約 300 MiB 的預算。前者優先移除離目前位置較遠的頁面，後者優先移除最早的快照。相關數值集中在 [constants.py](../pdfreader/constants.py)。

## 測試

```powershell
python -m unittest discover -s tests -v
```

測試會自己產生範例 PDF(數位檔、模擬掃描檔、加密檔),使用獨立的設定檔,不會動到你真正的設定。
需要桌面環境(會建立真正的視窗);沒有 Windows OCR 時,OCR 那組測試會自動略過。
目前新增已知問題時,請用 `@unittest.expectedFailure` 標記對應的測試,修好後再拿掉標記。

## 已知問題

- 用繁體「軟體」搜尋,找不到簡體的「软件」(簡繁轉換不是一對一);反過來搜簡體可以找到繁體。

## 設定檔

`%APPDATA%\PDFReader\config.json`(最近開啟、閱讀進度、閱讀模式、視窗大小)。
環境變數 `PDFREADER_CONFIG` 可指定其他位置。

## 待辦

- 打包成執行檔(PyInstaller)與安裝檔(Inno Setup),支援在檔案總管對 PDF 按兩下開啟
  (OCR 的 PowerShell 腳本內嵌在 `ocr.py`,不需要額外打包資料檔)

