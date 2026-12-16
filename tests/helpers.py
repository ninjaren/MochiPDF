"""測試共用工具:自動產生範例 PDF、建立使用獨立設定檔的 Reader、攔截會跳出來的訊息框。

執行全部測試(在專案根目錄):
    python -m unittest discover -s tests -v
需要有桌面環境(會建立真正的 tkinter 視窗,但不會顯示操作)。
"""
import io
import os
import random
import shutil
import sys
import tempfile
import tkinter as tk
import unittest
from tkinter import messagebox, simpledialog

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import pymupdf as fitz                      # noqa: E402
from PIL import Image, ImageFilter          # noqa: E402

import pdfreader.config as config           # noqa: E402
from pdfreader.app import Reader            # noqa: E402

FONT_TRAD = r"C:\Windows\Fonts\msjh.ttc"    # 微軟正黑體(繁體)
FONT_SIMP = r"C:\Windows\Fonts\msyh.ttc"    # 微軟雅黑(簡體)


# ---------------------------------------------------------------------------
# 範例 PDF 產生器
# ---------------------------------------------------------------------------
def make_digital(path, pages=1):
    """有文字的 PDF:每頁有「简体 + 英文」與「第二行」兩行字。"""
    d = fitz.open()
    for i in range(pages):
        p = d.new_page()
        p.insert_text((72, 100), "这个软件 abc 很好用", fontsize=20, fontname="cjk", fontfile=FONT_SIMP)
        p.insert_text((72, 140), "第二行 Second line 数据库", fontsize=14, fontname="cjk", fontfile=FONT_SIMP)
        p.insert_text((72, 700), f"page {i + 1}", fontsize=10, fontname="helv")
    d.save(path)
    return path


def make_mixed(path):
    """兩頁:第 1 頁簡體「这个软件」、第 2 頁繁體「軟體」,測簡繁互通搜尋用。"""
    d = fitz.open()
    d.new_page().insert_text((72, 100), "这个软件", fontsize=20, fontname="cjk", fontfile=FONT_SIMP)
    d.new_page().insert_text((72, 100), "數據庫 軟體 software", fontsize=20, fontname="cjk", fontfile=FONT_TRAD)
    d.save(path)
    return path


def make_styles(path):
    """同一行有三種字型:粗體英文 + 中文 + 襯線英文,測改字大小時右邊的字會不會被蓋住。"""
    d = fitz.open()
    p = d.new_page()
    x = 72
    for text, font, ff in (("Bold ", "hebo", None), ("这个软件", "cjk", FONT_SIMP), (" Serif tail", "tiro", None)):
        kw = dict(fontfile=ff) if ff else {}
        p.insert_text((x, 120), text, fontsize=20, fontname=font, **kw)
        x += fitz.Font(fontfile=ff).text_length(text, fontsize=20) if ff else fitz.get_text_length(text, fontname=font, fontsize=20)
    d.save(path)
    return path


def make_scan(path, rotate_page=None):
    """模擬掃描檔(只有圖片、沒有文字層):第 1 頁繁體、第 2 頁簡體。
    把有文字的頁面渲染成圖片,加上輕微歪斜、模糊與雜訊,再存成只有圖片的 PDF。
    rotate_page=0 時,第 1 頁改成「圖片橫放、頁面旋轉 270 度」的樣子(顯示出來仍是正的)。"""
    rnd = random.Random(7)
    sample = [
        (FONT_TRAD, ["資料庫管理系統是用來儲存與管理大量資料的軟體,", "使用者可以透過查詢語言快速取得所需的資訊。"]),
        (FONT_SIMP, ["数据库管理系统是用来存储与管理大量数据的软件,", "用户可以通过查询语言快速获取所需的信息。"]),
    ]
    out = fitz.open()
    for n, (font, lines) in enumerate(sample):
        src = fitz.open()
        p = src.new_page()
        y = 90
        for ln in lines:
            p.insert_text((72, y), ln, fontsize=12, fontname="cjk", fontfile=font)
            y += 26
        img = Image.open(io.BytesIO(src[0].get_pixmap(dpi=200).tobytes("png"))).convert("L")
        img = img.rotate(rnd.uniform(-0.8, 0.8), resample=Image.BICUBIC, fillcolor=255).filter(ImageFilter.GaussianBlur(0.6))
        px = img.load()
        for _ in range(img.width * img.height // 120):   # 撒一些雜訊點
            x, y = rnd.randrange(img.width), rnd.randrange(img.height)
            px[x, y] = max(0, px[x, y] - rnd.randint(40, 120))
        rot = rotate_page == n
        if rot:
            img = img.rotate(-90, expand=True)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        page = out.new_page(width=img.width * 72 / 200, height=img.height * 72 / 200)
        page.insert_image(page.rect, stream=buf.getvalue())
        if rot:
            page.set_rotation(270)
    out.save(path)
    return path


def make_encrypted(path, user_pw="u", owner_pw="o"):
    """有密碼的 PDF,內容是 "secret"。"""
    d = fitz.open()
    d.new_page().insert_text((72, 100), "secret", fontsize=20, fontname="helv")
    d.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=user_pw, owner_pw=owner_pw)
    return path


# ---------------------------------------------------------------------------
# 測試基底類別
# ---------------------------------------------------------------------------
class E:
    """假的滑鼠事件(只需要 x、y)。"""


class AppCase(unittest.TestCase):
    """每個測試各自一個暫存資料夾、一個獨立設定檔、一個 tkinter 視窗,測完自動清掉。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pdfreader_test_")
        self._old_cfg = config.CONFIG_FILE
        config.CONFIG_FILE = os.path.join(self.tmp, "config.json")   # 不動使用者真正的設定檔
        self.msgs = []                  # 攔截到的訊息框:[(種類, 標題, 內容)]
        self.answers = []               # 密碼輸入框要依序回答的內容(None = 按取消)
        self._saved = {n: getattr(messagebox, n) for n in ("showinfo", "showerror", "showwarning", "askyesnocancel")}
        self._saved_ask = simpledialog.askstring
        messagebox.showinfo = lambda t="", b="", **k: self.msgs.append(("info", t, b))
        messagebox.showerror = lambda t="", b="", **k: self.msgs.append(("error", t, b))
        messagebox.showwarning = lambda t="", b="", **k: self.msgs.append(("warn", t, b))
        messagebox.askyesnocancel = lambda *a, **k: False             # 有未存檔修改時一律回答「否」
        simpledialog.askstring = lambda *a, **k: self.answers.pop(0) if self.answers else None
        self.roots = []

    def tearDown(self):
        for r in self.roots:
            try:
                r.destroy()
            except tk.TclError:
                pass
        for n, f in self._saved.items():
            setattr(messagebox, n, f)
        simpledialog.askstring = self._saved_ask
        config.CONFIG_FILE = self._old_cfg
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, name):
        """暫存資料夾裡的檔案路徑。"""
        return os.path.join(self.tmp, name)

    def open_app(self, path=None, size="1200x700+30+30"):
        """建立視窗與 Reader(path 為 None 時是空白啟動)。"""
        root = tk.Tk()
        root.geometry(size)
        self.roots.append(root)
        root.update()
        self.root = root
        self.app = Reader(root, path)
        root.update()
        return self.app

    def event_at(self, pg, k):
        """第 pg 頁第 k 個字中心位置的滑鼠事件(畫布座標換成視窗座標)。"""
        a = self.app
        ch = a.page_chars(pg)[0][k]["bbox"]
        cw = max(a.canvas.winfo_width(), a.total_w)
        e = E()
        e.x = int(cw / 2 - a.sizes[pg][0] / 2 + (ch[0] + ch[2]) / 2 * a.zoom - a.canvas.canvasx(0))
        e.y = int(a.offsets[pg] + (ch[1] + ch[3]) / 2 * a.zoom - a.canvas.canvasy(0))
        return e

    def select_chars(self, pg, k0, k1):
        """用滑鼠事件模擬「從第 k0 個字拖曳到第 k1 個字」。"""
        a = self.app
        a.goto_page(pg)
        a.render()
        self.root.update()
        a.on_press(self.event_at(pg, k0))
        a.on_drag(self.event_at(pg, k1))
        a.on_release(None)

    def page_text(self, pg=0):
        """第 pg 頁所有字元串成的字串(依閱讀順序)。"""
        return "".join(c["c"] for c in self.app.page_chars(pg)[0])
