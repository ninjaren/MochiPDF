"""字型與文字相關的小工具:判斷樣式、挑選寫回文字時用的字型、顏色轉換、字元分類。"""
import os

# ---------- 寫入文字時的字型選擇 ----------
FONT_DIR = r"C:\Windows\Fonts"


def font_style(span):
    """從原文字片段判斷樣式:(粗體, 斜體, 等寬, 襯線體, 楷體)。依字型旗標與字型名稱判斷。"""
    name = str(span.get("font", "")).lower()
    flags = int(span.get("flags", 0))   # PyMuPDF 旗標:2 斜體、4 襯線、8 等寬、16 粗體
    bold = bool(flags & 16) or any(k in name for k in ("bold", "black", "heavy", "-bd", "粗"))
    italic = bool(flags & 2) or any(k in name for k in ("italic", "oblique"))
    mono = bool(flags & 8) or any(k in name for k in ("courier", "mono", "consolas"))
    serif = (bool(flags & 4) or any(k in name for k in (
        "times", "song", "ming", "serif", "roman", "georgia", "cambria", "宋", "明"))) and "sans" not in name
    kai = any(k in name for k in ("kai", "楷"))
    return bold, italic, mono, serif, kai


def base14_name(bold, italic, mono, serif):
    """英數字用 PDF 內建字型:依樣式挑 Helvetica / Times / Courier 的對應版本。"""
    i = (1 if bold else 0) + (2 if italic else 0)   # 0 一般、1 粗、2 斜、3 粗斜
    if mono:
        return ("cour", "cobo", "coit", "cobi")[i]
    if serif:
        return ("tiro", "tibo", "tiit", "tibi")[i]
    return ("helv", "hebo", "heit", "hebi")[i]


def pick_cjk(bold, serif, kai):
    """中文字用系統字型:楷體→楷體、襯線→細明體、粗體→微軟正黑體粗體,其餘→微軟正黑體。回傳檔案路徑或 None。"""
    names = []
    if kai:
        names.append("kaiu.ttf")
    if serif:
        names.append("mingliu.ttc")
    if bold:
        names.append("msjhbd.ttc")
    names += ["msjh.ttc", "mingliu.ttc", "kaiu.ttf", "msyh.ttc"]
    for n in names:
        p = os.path.join(FONT_DIR, n)
        if os.path.exists(p):
            return p
    return None


def ocr_font_paths():
    """OCR 隱形文字層可用的系統字型(依序:微軟正黑體、微軟雅黑、細明體),只回傳存在的檔案。
    依序挑第一個「涵蓋全部字元」的字型,所以繁體與簡體字都能正確寫入。"""
    return [p for p in (os.path.join(FONT_DIR, n) for n in ("msjh.ttc", "msyh.ttc", "mingliu.ttc"))
            if os.path.exists(p)]


def hex_to_rgb(h):
    """把 "#rrggbb" 轉成 PDF 使用的 (r, g, b),每個值介於 0~1。"""
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def char_kind(c):
    """把字元分成幾類,雙擊選詞時用來判斷「同一類連續的字」。"""
    if "\u4e00" <= c <= "\u9fff":
        return "cjk"       # 中日韓漢字
    if c.isascii() and c.isalnum():
        return "alnum"     # 英文字母與數字
    if c.isspace():
        return "space"
    return "punct"         # 標點與其他符號(單獨成一個詞)
