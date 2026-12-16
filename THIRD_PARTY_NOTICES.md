# 第三方授權

MochiPDF 本身以 [AGPL-3.0](LICENSE) 授權。以下是它使用的主要第三方套件與各自的授權
（依本專案開發環境中實際安裝的版本整理；各套件的完整授權文字請見其官方專案）。

| 套件 | 用途 | 授權 |
|---|---|---|
| [PyMuPDF](https://github.com/pymupdf/PyMuPDF) | 讀取、渲染、修改 PDF | AGPL-3.0（或 Artifex 商業授權；本專案採用 AGPL-3.0） |
| [sv-ttk](https://github.com/rdbende/Sun-Valley-ttk-theme) | Windows 11 風格的介面主題 | MIT |
| [opencc-python-reimplemented](https://github.com/yichen0831/opencc-python) | 簡繁轉換 | Apache-2.0 |
| [Pillow](https://github.com/python-pillow/Pillow)（選用） | 加速頁面顯示 | MIT-CMU（HPND） |
| [tkinterdnd2](https://github.com/Eliav2/tkinterdnd2)（選用） | 拖放開檔 | MIT |
| [fontTools](https://github.com/fonttools/fonttools)（選用） | 存檔時縮小內嵌字型 | MIT |
| [PyInstaller](https://github.com/pyinstaller/pyinstaller)（僅打包時） | 打包成 Windows 執行檔 | GPL-2.0-or-later，含允許打包散布任何程式的例外條款 |
| Python 與 tkinter | 執行環境與介面 | PSF License / Tcl-Tk 授權 |

**字型**：程式在使用者的電腦上讀取 Windows 內建的中文字型（微軟正黑體等）來寫入文字，
這些字型不隨本專案散布，仍受 Microsoft 的授權約束。

**OCR**：使用 Windows 內建的文字辨識功能，屬作業系統元件，不隨本專案散布。
