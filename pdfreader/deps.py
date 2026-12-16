"""選用套件的載入:Pillow、tkinterdnd2、OpenCC。沒安裝時對應功能自動停用,不會讓程式當掉。"""
try:  # Pillow:把頁面轉成 tk 圖片比內建的 PPM 方式快;沒安裝就退回內建做法
    from PIL import Image, ImageTk
except Exception:
    Image = ImageTk = None

try:  # tkinterdnd2:支援把 PDF 檔案拖進視窗;沒安裝就沒有拖放功能
    from tkinterdnd2 import DND_FILES, TkinterDnD
except Exception:
    DND_FILES = TkinterDnD = None

# ---------- 簡繁轉換(OpenCC)----------
try:
    from opencc import OpenCC
    _S2T = OpenCC("s2twp")        # 簡體 → 台灣繁體(連慣用詞一起轉,例如 软件 → 軟體)
    _S2T_PLAIN = OpenCC("s2t")    # 簡體 → 繁體(只轉字),搜尋時用
    _T2S = OpenCC("t2s")          # 繁體 → 簡體,搜尋時用
except Exception:  # 沒安裝 opencc 時不讓程式當掉,按下轉換按鈕時再提示安裝
    _S2T = _S2T_PLAIN = _T2S = None
