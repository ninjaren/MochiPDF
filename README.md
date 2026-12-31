# 輕量 PDF 閱讀器

輕量 Windows PDF 閱讀器，支援中文編輯、簡繁轉換、跨簡繁搜尋、閱讀模式，以及掃描 PDF 的 Windows 內建 OCR。

![戴薄荷綠領巾的小貓在窗邊看書，身旁的電腦開著山林圖文 PDF](docs/images/cover.webp)

在 Windows 上閱讀中文 PDF，從上次停下的地方繼續看。遇到簡體字，可以只轉換選取的段落。遇到一整頁都是圖片的掃描檔，也能用 Windows 內建的 OCR 加入可搜尋的文字層。

[**介紹網頁**](https://mochipdf.allenlin.workers.dev) · [**下載最新版**](https://github.com/ninjaren/MochiPDF/releases/latest) · [安裝與啟動](#安裝與啟動) · [操作圖解](docs/guide.md) · [快捷鍵](docs/guide.md#快捷鍵) · [開發指南](docs/development.md) · [授權說明](docs/license.md)

## 實際畫面

![閱讀器開啟範例文件「山林散步」，左側是目錄，搜尋列顯示山林的兩筆結果](docs/images/reader.png)

按 **Ctrl + F** 搜尋「山林」。橘色是目前這一筆，黃色是其他符合的文字。按 **F3** 就能跳到下一筆。

## 安裝與啟動

### 直接下載執行檔(不需要安裝 Python)

1. 到 [Releases 頁面](https://github.com/ninjaren/MochiPDF/releases/latest)下載 `MochiPDF-版本-Windows-x64.zip`。
2. 解壓縮後按兩下 `MochiPDF.exe`。
3. 按「開啟」選檔，或把 PDF 拖進視窗。

適用 Windows 10 / 11（64 位元）。執行檔沒有數位簽章，Windows SmartScreen 可能會跳出警告。

### 從原始碼執行

準備好 Windows、Python 3 和 tkinter，在含有 `pdf_reader.py` 的資料夾開啟 PowerShell，執行下列指令。

```powershell
python -m pip install -r requirements.txt
python pdf_reader.py
```

按 **Ctrl + O** 選檔，或把 PDF 拖進視窗。也可以直接指定檔案。

```powershell
python pdf_reader.py "C:\Books\山林散步.pdf"
```

相依套件列在 [requirements.txt](requirements.txt)，其中 Pillow 可加快顯示，tkinterdnd2 提供拖放開檔，fonttools 可縮小存檔時嵌入的字型。

## 挑一件事試試

![閱讀、搜尋、編輯、簡轉繁、OCR 辨識與閱讀進度](docs/images/features.webp)

| 想做什麼 | 從哪裡開始 |
| --- | --- |
| 接著讀上次的文件 | 從「最近開啟」選檔，按 **F5** 切換[閱讀模式](docs/guide.md#閱讀與翻頁) |
| 找到一段話再複製 | **Ctrl + F** 搜尋，拖曳[選取文字](docs/guide.md#選字與搜尋)，按 **Ctrl + C** |
| 把「阅读」轉成「閱讀」 | 按 **E** 開啟[編輯文字](docs/guide.md#編輯與簡轉繁)，反白後按「簡→繁」 |
| 把內容帶到筆記軟體 | 從「檔案」選單選[匯出成 Markdown](docs/guide.md#匯出成-markdown) |
| 拿掉不要的頁面 | 在頁面上按右鍵，或用編輯列的[刪除本頁](docs/guide.md#刪除頁面) |
| 掃描檔選不到字 | 按「辨識全文」，完成後[搜尋並存檔](docs/guide.md#掃描檔辨識) |

> 第一次編輯或辨識時，建議用 **Ctrl + Shift + S** 另存副本。掃描頁加上文字層後可選取、複製和搜尋，原圖上的字仍無法直接修改。

## 開發與測試

以 Python、tkinter 和 PyMuPDF 建立桌面介面，使用 OpenCC 處理簡繁轉換。主視窗 `Reader` 組合八個功能模組，共用同一份文件與閱讀狀態。

[查看架構圖與模組分工](docs/development.md#程式結構) · [執行測試](docs/development.md#測試) · [已知問題](docs/development.md#已知問題) · [設定檔](docs/development.md#設定檔)

## 授權

本專案以 **GNU Affero 通用公共授權 v3.0（AGPL-3.0）** 開放：可以自由使用、研究、修改與散布，但散布（含修改版與執行檔）時必須同樣以 AGPL-3.0 提供對應的原始碼。詳見 [LICENSE](LICENSE)、[授權說明](docs/license.md) 與 [第三方授權](THIRD_PARTY_NOTICES.md)。
