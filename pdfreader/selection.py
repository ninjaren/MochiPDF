"""文字選取:滑鼠反白、雙擊 / 三擊、複製、全選與相關快捷鍵。"""
import bisect

import pymupdf as fitz

from .constants import SEL_FILL
from .fonts import char_kind


class SelectionMixin:
    """文字選取:滑鼠反白、雙擊 / 三擊、複製、全選與相關快捷鍵。"""

    # =====================================================================
    # 文字選取(滑鼠反白)
    # =====================================================================
    def page_chars(self, i):
        """取得第 i 頁每一個字的位置資料,並快取。

        回傳 (chars, lines, lboxes):
            chars  -- 依閱讀順序排列的字元清單,每個字是 dict:
                      c 字元、bbox 外框、origin 基線起點、line 所屬行編號、span 所屬片段編號、info 字號與顏色
            lines  -- {行編號: [該行的字元序號, ...]}
            lboxes -- {行編號: (x0, y0, x1, y1)} 每一行的外框
        """
        if i in self.chars_cache:
            return self.chars_cache[i]
        chars, lines = [], {}
        lid = sid = 0   # 行編號、片段編號(各自遞增,當作唯一識別)
        data = self.doc[i].get_text("rawdict", sort=True)   # sort=True:區塊由上到下、由左到右排序
        # ---- 先把每個 PDF「行」整理成一筆紀錄 ----
        recs = []
        for blk in data["blocks"]:
            if blk.get("type") != 0:   # 只處理文字區塊
                continue
            for line in blk["lines"]:
                spans = [sp for sp in line["spans"] if sp["chars"]]
                if not spans:
                    continue
                recs.append({"order": len(recs),                                  # 原本的閱讀順序
                             "y": spans[0]["chars"][0]["origin"][1],              # 基線高度
                             "size": max(sp["size"] for sp in spans),
                             "x0": min(sp["bbox"][0] for sp in spans), "x1": max(sp["bbox"][2] for sp in spans),
                             "spans": spans})
        # ---- 把「同一條基線、緊貼在一起」的行接成一行 ----
        # 為什麼要接:編輯行尾的字時,改寫的文字是另外一段(獨立的文字區塊),排序後會跑到整頁最前面,
        # 複製出來的順序就亂了。依基線與水平位置把它們接回同一行,順序就會是由左到右。
        runs = []
        by_y = sorted(recs, key=lambda r: r["y"])
        k = 0
        while k < len(by_y):
            cluster = [by_y[k]]                       # 基線高度相近的一群
            k += 1
            while k < len(by_y) and abs(by_y[k]["y"] - cluster[0]["y"]) <= 0.35 * min(by_y[k]["size"], cluster[0]["size"]):
                cluster.append(by_y[k])
                k += 1
            cur = None
            for r in sorted(cluster, key=lambda r: r["x0"]):
                size = max(r["size"], cur["size"]) if cur else 0
                if cur and -0.3 * size <= r["x0"] - cur["x1"] <= 1.2 * size:     # 前一段的右緣緊接著這一段
                    cur["spans"] = cur["spans"] + r["spans"]
                    cur["x1"] = max(cur["x1"], r["x1"])
                    cur["size"] = size
                else:
                    cur = dict(r)                     # 新的一行(位置沿用它最左邊那段的原始順序)
                    runs.append(cur)
        runs.sort(key=lambda r: r["order"])
        for run in runs:
            lid += 1
            for sp in run["spans"]:
                sid += 1
                info = {"size": sp["size"], "color": sp["color"],
                        "flags": sp.get("flags", 0), "font": sp.get("font", "")}   # 字型旗標與名稱,寫回文字時用來還原粗體、斜體等樣式
                for ch in sp["chars"]:
                    lines.setdefault(lid, []).append(len(chars))
                    chars.append({"c": ch["c"], "bbox": ch["bbox"], "origin": ch["origin"],
                                  "line": lid, "span": sid, "info": info})
        lboxes = {}
        for lid, idxs in lines.items():   # 計算每一行的外框(行內所有字外框的聯集)
            bs = [chars[k]["bbox"] for k in idxs]
            lboxes[lid] = (min(b[0] for b in bs), min(b[1] for b in bs),
                           max(b[2] for b in bs), max(b[3] for b in bs))
        self.chars_cache[i] = (chars, lines, lboxes)
        return self.chars_cache[i]

    def locate(self, cx, cy):
        """把畫布座標換算成 (頁碼, 頁面內座標)。游標不在任何頁面上時,取最近的一頁。"""
        cw = max(self.canvas.winfo_width(), self.total_w)
        n = len(self.offsets)
        k = bisect.bisect_right(self.offsets, cy) - 1   # 頂端在 cy 之上的最後一頁;最近的頁面一定是 k 或 k+1
        best, best_d = None, None
        for i in (k, k + 1):
            if 0 <= i < n:
                off, h = self.offsets[i], self.sizes[i][1]
                d = 0 if off <= cy <= off + h else min(abs(cy - off), abs(cy - off - h))
                if best_d is None or d < best_d:
                    best, best_d = i, d
        off, (w, _) = self.offsets[best], self.sizes[best]
        x0 = cw / 2 - w / 2   # 頁面是水平置中的
        return best, fitz.Point((cx - x0) / self.zoom, (cy - off) / self.zoom)

    def hit_char(self, i, pt):
        """在第 i 頁找出最靠近 pt 的那個字,回傳字序號;整頁沒有文字則回傳 None。"""
        chars, lines, lboxes = self.page_chars(i)
        if not chars:
            return None

        def gap(v, lo, hi):   # v 到區間 [lo, hi] 的距離,在區間內為 0
            return 0 if lo <= v <= hi else min(abs(v - lo), abs(v - hi))

        # 先挑「最靠近的一行」:垂直距離優先,其次水平距離(雙欄排版時才不會選錯欄)
        lid = min(lboxes, key=lambda k: (gap(pt.y, lboxes[k][1], lboxes[k][3]),
                                         gap(pt.x, lboxes[k][0], lboxes[k][2])))
        # 再在該行挑水平上最靠近的字
        return min(lines[lid], key=lambda k: gap(pt.x, chars[k]["bbox"][0], chars[k]["bbox"][2]))

    def on_press(self, e):
        """滑鼠按下:記錄選取起點,並取消舊的選取。"""
        self.canvas.focus_set()   # 讓鍵盤焦點離開輸入框,Ctrl+C 才會複製選取文字
        if not self.doc:
            return
        self.clear_selection()
        pg, pt = self.locate(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
        idx = self.hit_char(pg, pt)
        self.anchor = (pg, idx) if idx is not None else None
        self.press_xy = (e.x, e.y)
        self.moved = False

    def on_drag(self, e):
        """滑鼠拖曳:從起點到目前位置反白;拖到視窗上下邊緣時自動捲動。"""
        if not (self.doc and self.anchor):
            return
        if not self.moved and abs(e.x - self.press_xy[0]) + abs(e.y - self.press_xy[1]) < 4:
            return   # 移動太少視為單純點擊,不當作拖曳
        self.moved = True
        h = self.canvas.winfo_height()
        if e.y < 20:                                   # 靠近上緣:往上捲
            self.canvas.yview_scroll(-1, "units")
        elif e.y > h - 20:                             # 靠近下緣:往下捲
            self.canvas.yview_scroll(1, "units")
        self.render()
        pg, pt = self.locate(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
        idx = self.hit_char(pg, pt)
        if idx is not None:
            self.set_selection(self.anchor, (pg, idx))

    def on_release(self, _e):
        """滑鼠放開:若有選到文字,在狀態列顯示字數。"""
        if self.sel:
            self.set_status(f"已選取 {self.selection_count()} 個字")

    def on_double(self, e):
        """雙擊:選取游標所在的「詞」(同一類連續的字,例如一串中文、一個英文單字)。"""
        if not self.doc:
            return
        pg, pt = self.locate(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
        k = self.hit_char(pg, pt)
        if k is None:
            return
        chars, lines, _ = self.page_chars(pg)
        idxs = lines[chars[k]["line"]]            # 同一行的所有字
        pos = idxs.index(k)
        kind = char_kind(chars[k]["c"])
        lo = hi = pos
        if kind != "punct":                        # 標點符號只選自己,其他類型向左右擴張
            while lo > 0 and char_kind(chars[idxs[lo - 1]]["c"]) == kind:
                lo -= 1
            while hi < len(idxs) - 1 and char_kind(chars[idxs[hi + 1]]["c"]) == kind:
                hi += 1
        self.set_selection((pg, idxs[lo]), (pg, idxs[hi]))
        self.on_release(None)

    def on_triple(self, e):
        """三擊:選取整行。"""
        if not self.doc:
            return
        pg, pt = self.locate(self.canvas.canvasx(e.x), self.canvas.canvasy(e.y))
        k = self.hit_char(pg, pt)
        if k is None:
            return
        chars, lines, _ = self.page_chars(pg)
        idxs = lines[chars[k]["line"]]
        self.set_selection((pg, idxs[0]), (pg, idxs[-1]))
        self.on_release(None)

    def set_selection(self, a, b):
        """設定選取範圍(a、b 順序不拘,會自動排成由前到後),並重畫反白。"""
        lo, hi = (a, b) if a <= b else (b, a)
        self.sel = (lo, hi)
        self.draw_selection()
        self.update_sel_state()

    def clear_selection(self):
        """取消選取。"""
        self.sel = None
        self.canvas.delete("sel")
        self.update_sel_state()

    def segments(self):
        """依序產生選取範圍涵蓋的 (頁碼, 起始字序, 結束字序);跨頁時中間的頁整頁都算。"""
        if not self.sel:
            return
        lo, hi = self.sel
        for pg in range(lo[0], hi[0] + 1):
            chars = self.page_chars(pg)[0]
            if not chars:
                continue
            a = lo[1] if pg == lo[0] else 0
            b = hi[1] if pg == hi[0] else len(chars) - 1
            if a <= b:
                yield pg, a, b

    def selection_count(self):
        """目前選取了幾個字。"""
        return sum(b - a + 1 for _, a, b in self.segments())

    def selected_text(self):
        """把選取範圍轉成純文字;換行與換頁處補上換行符號。"""
        out = []
        for pg, a, b in self.segments():
            chars = self.page_chars(pg)[0]
            if out and out[-1] != "\n":
                out.append("\n")   # 換頁
            last = None
            for k in range(a, b + 1):
                if last is not None and chars[k]["line"] != last:
                    out.append("\n")   # 換行
                out.append(chars[k]["c"])
                last = chars[k]["line"]
        return "".join(out)

    def draw_selection(self):
        """在畫布上畫出反白(只畫目前看得到的頁面)。座標由 PDF 座標乘上縮放倍率換算。"""
        c = self.canvas
        c.delete("sel")
        if not self.sel:
            return
        cw = max(c.winfo_width(), self.total_w)
        for pg, a, b in self.segments():
            if pg not in self.items:   # 沒顯示在畫面上的頁面不用畫
                continue
            chars = self.page_chars(pg)[0]
            x0 = cw / 2 - self.sizes[pg][0] / 2   # 該頁左邊界
            off = self.offsets[pg]
            k = a
            while k <= b:                          # 把同一行連續被選到的字合成一個長方形
                j = k
                while j + 1 <= b and chars[j + 1]["line"] == chars[k]["line"]:
                    j += 1
                bs = [chars[m]["bbox"] for m in range(k, j + 1)]
                c.create_rectangle(
                    x0 + min(q[0] for q in bs) * self.zoom, off + min(q[1] for q in bs) * self.zoom,
                    x0 + max(q[2] for q in bs) * self.zoom, off + max(q[3] for q in bs) * self.zoom,
                    fill=SEL_FILL[self.mode], stipple="gray50", outline="", tags="sel")
                k = j + 1

    def copy_selection(self):
        """把選取的文字複製到剪貼簿。"""
        if not self.sel:
            return
        text = self.selected_text()
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.set_status(f"已複製 {len(text.replace(chr(10), ''))} 個字")

    def select_all(self):
        """全選整份文件的文字。只需要找到第一個與最後一個有文字的頁面,不必掃過每一頁。"""
        if not self.doc:
            return
        n = len(self.doc)
        first = next((i for i in range(n) if self.page_chars(i)[0]), None)
        if first is None:
            self.set_status("這份 PDF 沒有可選取的文字(掃描檔需先 OCR)")
            return
        last = next(i for i in range(n - 1, -1, -1) if self.page_chars(i)[0])
        self.set_selection((first, 0), (last, len(self.page_chars(last)[0]) - 1))
        self.on_release(None)

    # ---- 鍵盤快捷鍵(輸入框裡打字時不攔截)----
    def on_key_copy(self, _e):
        if self.in_entry():
            return None            # 讓輸入框自己處理複製
        self.copy_selection()
        return "break"

    def on_key_select_all(self, _e):
        if self.in_entry():
            return None
        self.select_all()
        return "break"

    def on_key_delete(self, _e):
        if self.edit_mode and not self.in_entry():
            self.delete_selection()

    def on_escape(self, _e):
        """Esc:有選取就取消選取;否則若搜尋列開著就關閉;再不然結束全螢幕。"""
        if self.sel:
            self.clear_selection()
            self.set_status()
        elif self.find_bar.winfo_ismapped():
            self.close_find()
        elif self.v_full.get():
            self.flip(self.v_full, self.toggle_full)

    def on_key_find(self, _e):
        """Ctrl+F:開啟搜尋列。"""
        self.open_find()
        return "break"
