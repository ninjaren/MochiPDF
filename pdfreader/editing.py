"""文字編輯:改色 / 改字號 / 簡轉繁 / 取代 / 刪除、整頁與全文轉換、編輯模式與復原。"""
import os

import tkinter as tk
from tkinter import messagebox
from tkinter import ttk

import pymupdf as fitz

from .deps import _S2T
from .constants import MAX_UNDO, UNDO_BUDGET
from .busy import guarded, busy
from .fonts import font_style, base14_name, pick_cjk, hex_to_rgb
from .dialogs import ask_edit_text


class EditMixin:
    """文字編輯:改色 / 改字號 / 簡轉繁 / 取代 / 刪除、整頁與全文轉換、編輯模式與復原。"""

    # =====================================================================
    # 對選取文字進行修改(改色 / 簡轉繁 / 取代 / 刪除)
    # =====================================================================
    @guarded
    def apply_to_selection(self, transform, color=None, done="已修改", fit=True, size_delta=0, keep=False):
        """對目前選取的文字套用修改。

        參數:
            transform  -- 函式:輸入原文字,回傳新文字(回傳空字串代表刪除)
            color      -- 要改成的顏色 "#rrggbb";None 表示沿用原色
            done       -- 完成後顯示在狀態列的訊息
            fit        -- True:新文字太寬時自動縮小字號;False:維持字號(取代文字、調整字號時用)
            size_delta -- 字號要增減幾點(正數放大、負數縮小)
            keep       -- True:文字內容不變的修改(改色、調字號)完成後,盡量保留選取範圍,方便連續操作
        做法:把每一行的字依「字型片段 + 是否被選取」分組,算出新文字,
              再交給 rewrite_lines 處理(遮掉舊字並寫回,右邊的字會跟著平移,不會互相蓋住)。
        """
        if not (self.sel and self.doc):
            return
        if any(self.is_ocr_page(pg) for pg, _a, _b in self.segments()):
            self.warn_ocr_page()   # 掃描頁的畫面是圖片,改隱形文字層沒有意義
            return
        self.snapshot()   # 先存快照,方便復原
        before = (self.sel, self.selected_text()) if keep else None
        total = 0
        for pg, a, b in list(self.segments()):
            chars, lines, _ = self.page_chars(pg)
            picked = set(range(a, b + 1))   # 被選到的字序號
            # 被選取範圍碰到的行,依閱讀順序處理
            lids = sorted({chars[k]["line"] for k in picked}, key=lambda lid: lines[lid][0])
            line_groups = []
            for lid in lids:
                groups, cur = [], None
                for k in lines[lid]:
                    ch = chars[k]
                    key = (ch["span"], k in picked)   # 同一片段且同樣選取狀態的連續字歸為一組
                    if cur and cur["key"] == key:
                        cur["chars"].append(ch)
                    else:
                        cur = {"key": key, "chars": [ch]}
                        groups.append(cur)
                row = []
                for g in groups:
                    cs = g["chars"]
                    old = "".join(c["c"] for c in cs)
                    bb = [c["bbox"] for c in cs]
                    box = (min(q[0] for q in bb), min(q[1] for q in bb),
                           max(q[2] for q in bb), max(q[3] for q in bb))
                    info = cs[0]["info"]
                    # 組成一個「假的 span」,讓 put_text 沿用字號、原色、字型樣式與基線位置
                    pseudo = {"size": info["size"], "color": info["color"], "flags": info["flags"],
                              "font": info["font"], "origin": cs[0]["origin"], "bbox": box}
                    if g["key"][1]:   # 被選取的組:套用修改
                        new = transform(old)
                        changed = new != old or color is not None or size_delta != 0
                        row.append((pseudo, new, changed, color, fit, size_delta))
                    else:             # 沒被選取的組:原文字、原色,只是必要時跟著重寫
                        row.append((pseudo, old, False, None, True, 0))
                line_groups.append(row)
            total += self.rewrite_lines(self.doc[pg], line_groups)
        if total == 0:
            self.undo_stack.pop()   # 什麼都沒改,丟掉剛存的快照
            self.set_status("選取的內容沒有需要變更的地方")
            return
        self.modified = True
        self.clear_selection()      # 文字位置已改變,舊的選取範圍暫時失效
        self.refresh_view()
        if before:                  # 文字內容沒變的修改:嘗試還原選取範圍,並用文字內容比對確認沒選錯
            self.sel = before[0]
            if self.selected_text() == before[1]:
                self.draw_selection()
                self.update_sel_state()
            else:
                self.sel = None
        self.set_status(f"{done}(記得存檔)")

    def size_selection(self, delta):
        """把選取的文字放大或縮小 delta 點(右邊的字會跟著平移)。"""
        self.apply_to_selection(lambda t: t, size_delta=delta, fit=False, keep=True, done="已調整字號")

    def color_selection(self, hexcode):
        """把選取的文字改成指定顏色(文字內容不變)。"""
        self.apply_to_selection(lambda t: t, color=hexcode, keep=True, done="已改變字體顏色")

    def trad_selection(self):
        """把選取的文字由簡體轉成繁體。"""
        if _S2T is None:
            messagebox.showinfo("需要安裝套件", "請先執行:pip install opencc-python-reimplemented")
            return
        self.apply_to_selection(_S2T.convert, done="已將選取文字轉成繁體")

    def delete_selection(self):
        """刪除選取的文字。"""
        self.apply_to_selection(lambda t: "", done="已刪除選取文字")

    def replace_selection(self):
        """用對話框輸入新文字,取代選取的內容(新文字會寫在選取範圍的起點,其餘選取的字刪除)。"""
        if not self.sel:
            return
        old = self.selected_text().replace("\n", "")
        res = ask_edit_text(self.root, old)
        if res is None:
            return
        new, color = res
        if new == old and color is None:
            return
        first = [True]   # 只有第一組寫入新文字,其餘組一律清空

        def transform(_t):
            if first[0]:
                first[0] = False
                return new
            return ""

        self.apply_to_selection(transform, color=color, done="已取代選取文字", fit=False)

    # =====================================================================
    # 寫入文字與簡轉繁(整頁 / 全文)
    # =====================================================================
    def put_text(self, page, span, new, color_hex=None, fit=True, dx=0.0, size_delta=0):
        """在原文字片段(span)的位置寫入新文字,回傳實際寫出的寬度。

        字型:盡量沿用原本的樣式——粗體、斜體、等寬、襯線體會挑對應的字型;
              中文使用系統字型(一般→微軟正黑體、粗體→微軟正黑體粗體、襯線→細明體、楷體→楷體)。
        顏色:預設沿用原色,有指定 color_hex 時改用該顏色。
        字號:沿用原字號再加上 size_delta;fit=True 時若新文字比原本寬,會自動縮小(最小到 60%),避免蓋到旁邊的字。
        位置:起點取原文字的基線起點,再向右平移 dx(前面的字變寬或變窄時,右邊的字跟著平移)。
        """
        size = max(4.0, span["size"] + size_delta)
        if color_hex:
            color = hex_to_rgb(color_hex)              # 使用者指定的顏色
        else:
            color = fitz.sRGB_to_pdf(span["color"])    # 原本是整數色碼,轉成 PDF 用的 (r, g, b)
        origin = fitz.Point(span["origin"][0] + dx, span["origin"][1])   # 文字基線的起點
        box_w = span["bbox"][2] - span["bbox"][0]      # 原文字佔用的寬度
        bold, italic, mono, serif, kai = font_style(span)
        if new.isascii():                              # 純英數:用內建字型(依樣式選 Helvetica / Times / Courier)
            fn = dict(fontname=base14_name(bold, italic, mono, serif))
            measure = lambda s: fitz.get_text_length(new, fontname=fn["fontname"], fontsize=s)
        else:                                          # 含中文:嵌入系統的中文字型
            path = pick_cjk(bold, serif, kai)
            if path:
                fonts = self.__dict__.setdefault("_font_objs", {})   # 字型物件快取,不用每次重新載入
                font = fonts.setdefault(path, fitz.Font(fontfile=path))
                fn = dict(fontname=os.path.splitext(os.path.basename(path))[0], fontfile=path)
                measure = lambda s: font.text_length(new, fontsize=s)
            else:                                      # 找不到系統字型時,退而使用內建繁中字型
                fn = dict(fontname="china-t")
                measure = lambda s: fitz.get_text_length(new, fontname="china-t", fontsize=s)
        tw = measure(size)
        if fit and box_w > 0 and tw > box_w * 1.02:
            size = max(size * box_w / tw, size * 0.6)
            tw = measure(size)
        page.insert_text(origin, new, fontsize=size, color=color, **fn)
        if "fontfile" in fn:
            self._fonts_added = True   # 嵌入了系統字型,存檔時要縮小
        return tw

    def rewrite_lines(self, page, lines):
        """遮掉並重寫多行文字中「被改動的部分及其右邊」,回傳實際被改動的組數。

        為什麼要連右邊一起重寫:PDF 刪除中間的字之後,同一行右邊的字會往左靠,
        直接寫入新文字就會蓋到後面的字。所以從「第一個被改動的組」開始到行尾,
        整段先遮掉,再依各組原本的起點位置全部寫回,位置就不會跑掉。
        改動的組變寬或變窄時,它右邊的組會跟著平移(像 Word:刪掉幾個字,後面的字會補上來)。

        參數:
            lines -- 多行資料;每一行是 [(假span, 新文字, 是否改動, 顏色, fit, 字號增減), ...](由左到右)
        """
        todo = []   # 每一行要遮掉再寫回的那一段(由第一個被改動的組到行尾)
        for groups in lines:
            first = next((i for i, g in enumerate(groups) if g[2]), None)   # 第一個被改動的組
            if first is None:
                continue                      # 這一行沒有任何改動,完全不碰
            tail = groups[first:]             # 被改動的組與其右邊的組
            x0 = min(g[0]["bbox"][0] for g in tail)
            y0 = min(g[0]["bbox"][1] for g in tail)
            x1 = max(g[0]["bbox"][2] for g in tail)
            y1 = max(g[0]["bbox"][3] for g in tail)
            dy = (y1 - y0) * 0.2              # 上下各內縮 20%,避免誤刪上下相鄰行的字
            page.add_redact_annot(fitz.Rect(x0 + 0.5, y0 + dy, x1 - 0.5, y1 - dy), fill=False)
            todo.append(tail)
        if not todo:
            return 0
        # 套用遮蔽:fill=False 不塗白,圖片與向量線條都不動,只移除文字
        page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
        n_changed = 0
        for tail in todo:
            dx = 0.0   # 目前累積的平移量
            for sp, new, changed, color, fit, sdelta in tail:
                w_old = sp["bbox"][2] - sp["bbox"][0]
                if new.strip():   # 空字串或純空白不用寫(位置由各組起點決定)
                    w_new = self.put_text(page, sp, new, color, fit=fit, dx=dx, size_delta=sdelta)
                else:
                    w_new = 0.0 if changed else w_old   # 被刪除的組寬度歸零
                if changed:
                    dx += w_new - w_old
                    n_changed += 1
        return n_changed

    def convert_page_spans(self, page):
        """把一頁裡所有含簡體字的文字片段轉成繁體,回傳轉換了幾處。"""
        lines = []
        for blk in page.get_text("dict")["blocks"]:
            if blk.get("type") != 0:     # 0 = 文字區塊;其餘是圖片,跳過
                continue
            for line in blk["lines"]:
                row = []
                for sp in line["spans"]:
                    new = _S2T.convert(sp["text"])
                    row.append((sp, new, new != sp["text"], None, True, 0))   # 有變動才算改動
                lines.append(row)
        return self.rewrite_lines(page, lines)

    @guarded
    def convert_pages(self, indices):
        """轉換指定的多頁(頁碼清單,從 0 起算),過程顯示進度條,結束後更新畫面。"""
        if not self.doc:
            return
        if _S2T is None:
            messagebox.showinfo("需要安裝套件", "請先執行:pip install opencc-python-reimplemented")
            return
        skipped = [i for i in indices if self.is_ocr_page(i)]   # 掃描頁的字是圖片,轉了看不出來,直接跳過
        if skipped:
            indices = [i for i in indices if i not in skipped]
            if not indices:
                self.warn_ocr_page()
                return
        self.snapshot()   # 轉換前先存一份,方便復原
        # 進度視窗
        win = tk.Toplevel(self.root)
        win.title("簡轉繁")
        win.transient(self.root)
        frm = ttk.Frame(win, padding=20)
        frm.pack()
        lab = ttk.Label(frm, text="轉換中…")
        lab.pack(anchor="w")
        bar = ttk.Progressbar(frm, length=320, maximum=len(indices))
        bar.pack(pady=(10, 0))
        total = 0
        try:
            with busy(self, win):   # 轉換期間鎖住主視窗,避免中途開別的檔
                for n, i in enumerate(indices, 1):
                    total += self.convert_page_spans(self.doc[i])
                    bar["value"] = n
                    lab.configure(text=f"轉換中… 第 {i + 1} 頁 ({n}/{len(indices)})")
                    win.update()   # 讓進度條即時刷新
        finally:
            win.destroy()
        if total == 0:     # 什麼都沒轉:丟掉剛剛存的快照,不算一次修改
            self.undo_stack.pop()
            self.set_status("沒有找到需要轉換的簡體字(掃描檔需先 OCR)")
            return
        self.modified = True
        self.clear_selection()
        self.refresh_view()
        note = f"(跳過 {len(skipped)} 頁掃描頁)" if skipped else ""
        self.set_status(f"已轉成繁體,共 {total} 處{note}(記得存檔)")

    def convert_current_page(self):
        """只轉換目前所在的那一頁。"""
        self.convert_pages([self.current_page()])

    def convert_all_pages(self):
        """轉換整份文件的所有頁面。"""
        if self.doc:
            self.convert_pages(list(range(len(self.doc))))

    # =====================================================================
    # 編輯模式與復原
    # =====================================================================
    def toggle_edit(self):
        """開關編輯模式;開啟時顯示第二列「編輯工具」。"""
        self.edit_mode = self.v_edit.get()
        if self.edit_mode:
            self.edit_bar.pack(side="top", fill="x", after=self.top_sep)
        else:
            self.edit_bar.pack_forget()
        self.set_status()

    def snapshot(self):
        """修改前先把整份文件存成快照,供復原使用(最多 10 份,且總量不超過 UNDO_BUDGET)。"""
        self.undo_stack.append(self.doc.tobytes())
        # 份數與總記憶體都要受限:超過就丟最舊的(至少保留最近一份,掃描檔很大時才不會吃光記憶體)
        while len(self.undo_stack) > MAX_UNDO or (
                len(self.undo_stack) > 1 and sum(map(len, self.undo_stack)) > UNDO_BUDGET):
            self.undo_stack.pop(0)

    @guarded
    def undo(self):
        """復原上一次修改:還原成最近一份快照。"""
        if not self.doc or not self.undo_stack:
            return
        self.doc = self.open_bytes(self.undo_stack.pop())
        self.dims = [(p.rect.width, p.rect.height) for p in self.doc]
        self.modified = True
        self.chars_cache.clear()
        self._ocr_pages.clear()   # 復原後各頁是否為 OCR 頁要重新判斷
        self.clear_selection()
        self.layout()
        self.build_toc()
        self.check_scanned()
        self.set_status("已復原")
