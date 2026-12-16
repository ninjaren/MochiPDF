"""輕量 PDF 閱讀器(MochiPDF)

Copyright (C) 2026 ninjaren
授權:GNU Affero General Public License v3.0(AGPL-3.0),詳見 LICENSE。

功能:閱讀 / 縮放 / 目錄 / 日間・護眼・夜間模式 / 存檔・另存新檔
      滑鼠反白選取文字(像 Word)/ 複製 / 改字體顏色與字號 / 簡轉繁 / 取代 / 刪除
      搜尋文字(簡繁互通)/ 記住閱讀進度 / 最近開啟 / 拖放開檔 / 大檔案優化

用法:
    python pdf_reader.py            # 啟動後顯示空白畫面,再按「開啟」選檔
    python pdf_reader.py 檔案.pdf   # 啟動時直接開啟指定檔案(在檔案總管對 PDF 按兩下也是這樣)

滑鼠操作(像 Word):
    按住左鍵拖曳   反白選取文字(可跨行、跨頁,拖到視窗邊緣會自動捲動)
    雙擊           選取一個詞      三擊  選取整行
    點一下空白處   取消選取
    把 PDF 檔案拖進視窗   開啟該檔案

快捷鍵:
    Ctrl+O 開啟    Ctrl+S 存檔    Ctrl+Shift+S 另存新檔
    Ctrl+F 搜尋    F3 下一筆      Shift+F3 上一筆
    Ctrl+C 複製選取文字    Ctrl+A 全選    Esc 取消選取 / 關閉搜尋
    Ctrl+滾輪 或 + / -  縮放
    F4 目錄    F5 切換閱讀模式    F11 全螢幕
    E 編輯文字模式    Delete 刪除選取文字(編輯模式)    Ctrl+Z 復原
    PageUp / PageDown 翻頁    Home / End 跳到頭尾

需要的套件:
    pip install pymupdf sv-ttk opencc-python-reimplemented
    選用(建議安裝):pip install pillow tkinterdnd2
        pillow      頁面顯示更快
        tkinterdnd2 可以把 PDF 檔案拖進視窗開啟

程式碼依功能放在 pdfreader 資料夾:
    app.py        主視窗與介面          files.py      開啟 / 存檔 / 最近開啟 / 閱讀進度
    view.py       目錄、縮放、渲染      selection.py  滑鼠選取與複製
    editing.py    改字 / 簡轉繁 / 復原   search.py     Ctrl+F 搜尋
    config.py     設定檔   constants.py 常數   fonts.py 字型工具   dialogs.py 對話框   deps.py 選用套件
"""
# 為了相容(測試腳本與舊用法),把常用名稱從這裡也匯出
from pdfreader.app import Reader, main  # noqa: F401
from pdfreader.config import *  # noqa: F401,F403
from pdfreader.constants import *  # noqa: F401,F403
from pdfreader.deps import DND_FILES, Image, ImageTk, TkinterDnD  # noqa: F401

if __name__ == "__main__":
    main()
