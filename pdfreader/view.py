"""檢視:目錄、頁面跳轉、版面、縮放、渲染與快取、預先繪製。"""
import bisect

import tkinter as tk

import pymupdf as fitz

from .deps import Image, ImageTk
from .constants import GAP, MIN_ZOOM, MAX_ZOOM, CACHE_BUDGET, HINT_FG, SEPIA, NIGHT


class ViewMixin:
    """檢視:目錄、頁面跳轉、版面、縮放、渲染與快取、預先繪製。"""

    # =====================================================================
    # 目錄與頁面跳轉
    # =====================================================================
    def build_toc(self):
        """依 PDF 內建的書籤建立左側目錄樹。"""
        self.toc.delete(*self.toc.get_children())
        self.toc_pages.clear()
        entries = self.doc.get_toc(simple=True) if self.doc else []   # [[層級, 標題, 頁碼], ...]
        if not entries:
            self.toc.insert("", "end", text="(此 PDF 沒有目錄)")
            return
        parents = {0: ""}   # 各層級最近一個節點,用來掛上子節點
        for lvl, title, page in entries:
            lvl = max(1, lvl)
            parent = parents.get(lvl - 1, "")
            iid = self.toc.insert(parent, "end", text=title, open=lvl <= 1)   # 只預設展開第一層
            parents[lvl] = iid
            self.toc_pages[iid] = max(1, page)

    def on_toc_select(self, _e):
        """點選目錄項目時,跳到對應頁面。"""
        sel = self.toc.selection()
        if sel and sel[0] in self.toc_pages:
            self.goto_page(self.toc_pages[sel[0]] - 1)

    def goto_page(self, i):
        """捲動到第 i 頁(從 0 起算),超出範圍會自動夾在頭尾。"""
        if not self.doc or not self.offsets:
            return
        i = min(max(i, 0), len(self.offsets) - 1)
        self.canvas.yview_moveto((self.offsets[i] - GAP) / self.total_h)
        self.render()

    def toggle_toc(self):
        """顯示或隱藏左側目錄面板。"""
        self.show_toc = self.v_toc.get()
        if self.show_toc:
            self.toc_frame.pack(side="left", fill="y", before=self.canvas)
            self.toc_frame.pack_propagate(False)   # 固定寬度,不被內容撐開
        else:
            self.toc_frame.pack_forget()

    def current_page(self):
        """回傳目前畫面上方三分之一處所在的頁碼(從 0 起算)。用二分搜尋,頁數再多也很快。"""
        if not self.offsets:
            return 0
        mid = self.canvas.canvasy(self.canvas.winfo_height() / 3)
        return max(0, bisect.bisect_right(self.offsets, mid + GAP) - 1)

    def on_page_entry(self, _e):
        """在頁碼輸入框按 Enter:跳到輸入的頁碼。"""
        try:
            self.goto_page(int(self.page_entry.get()) - 1)
        except ValueError:
            pass   # 輸入的不是數字就忽略
        self.canvas.focus_set()

    def update_page_indicator(self):
        """更新工具列上的「目前頁碼 / 總頁數」(使用者正在輸入頁碼時不覆蓋他打的字)。"""
        if not self.doc:
            return
        if self.root.focus_get() is not self.page_entry:
            self.page_entry.delete(0, "end")
            self.page_entry.insert(0, str(self.current_page() + 1))
        self.page_total.configure(text=f"/ {len(self.doc)}")

    # =====================================================================
    # 檢視:版面、縮放、渲染
    # =====================================================================
    def toggle_full(self):
        """切換全螢幕。"""
        self.root.attributes("-fullscreen", self.v_full.get())

    def layout(self):
        """依目前縮放倍率,重新計算每一頁的大小與位置,並清空畫面重畫。

        每頁的原始大小(self.dims)開檔時就算好了,縮放時只要乘上倍率,不必再逐頁讀取。
        """
        self.cache.clear()
        self.canvas.delete("all")
        self.items.clear()
        self.sizes = [(w * self.zoom, h * self.zoom) for w, h in self.dims]
        self.offsets, y = [], GAP
        for _, h in self.sizes:
            self.offsets.append(y)   # 記錄這一頁的頂端座標
            y += h + GAP
        self.total_w, self.total_h = max(s[0] for s in self.sizes), y
        self._view_sig = None        # 讓 poll 重新更新畫面
        self._pf_queue = []          # 縮放後舊的預先繪製清單作廢
        self.render()

    def set_zoom(self, z):
        """設定縮放倍率(20%~400%),並盡量保持目前閱讀位置。選取與搜尋標示會跟著縮放。"""
        if not self.doc:
            return
        top = self.canvas.yview()[0]   # 縮放前的捲動比例
        self.zoom = max(MIN_ZOOM, min(z, MAX_ZOOM))
        self.layout()
        self.canvas.yview_moveto(top)
        self.render()
        self.set_status()

    def fit_width(self):
        """縮放到剛好符合視窗寬度。"""
        if self.doc:
            w1 = max(w for w, _ in self.dims)   # 最寬那頁在 100% 時的寬度
            self.set_zoom((self.canvas.winfo_width() - 40) / w1)

    def on_wheel(self, e):
        """滑鼠滾輪:上下捲動。"""
        self.canvas.yview_scroll(-1 * (e.delta // 120) * 3, "units")
        self.render()

    def on_zoom_wheel(self, e):
        """Ctrl+滾輪:縮放。回傳 "break" 避免同時觸發一般捲動。"""
        self.set_zoom(self.zoom * (1.1 if e.delta > 0 else 1 / 1.1))
        return "break"

    def page_image(self, i):
        """取得第 i 頁的圖片(依目前縮放與閱讀模式渲染,並快取)。

        快取依「記憶體預算」管理:超過 CACHE_BUDGET 就丟掉離這頁最遠、且目前不在畫面上的頁面。
        """
        key = (i, self.mode)
        hit = self.cache.get(key)
        if hit:
            return hit[0]
        pix = self.doc[i].get_pixmap(matrix=fitz.Matrix(self.zoom, self.zoom), alpha=False)
        if self.mode == "sepia":
            pix.tint_with(*SEPIA)              # 護眼:換成米黃紙張色調
        elif self.mode == "dark":
            pix.invert_irect(pix.irect)        # 夜間:先反相
            pix.tint_with(*NIGHT)              # 再調成柔和的深灰與淺灰
        if ImageTk is not None:                # 有 Pillow:直接用原始像素轉圖片,比 PPM 快很多
            img = ImageTk.PhotoImage(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
        else:
            img = tk.PhotoImage(data=pix.tobytes("ppm"))
        self.cache[key] = (img, pix.width * pix.height * 4)
        total = sum(v[1] for v in self.cache.values())
        while total > CACHE_BUDGET:
            # 只能丟「目前沒顯示在畫面上」的頁面(畫面上的圖片被丟掉會變空白)
            cand = [k for k in self.cache if k != key and k[0] not in self.items]
            if not cand:
                break
            far = max(cand, key=lambda k: abs(k[0] - i))
            total -= self.cache.pop(far)[1]
        return img

    def visible_range(self, top, bottom):
        """回傳畫面範圍 [top, bottom] 內看得到的頁碼清單。用二分搜尋找起點,不必掃過所有頁。"""
        n = len(self.offsets)
        i = max(0, bisect.bisect_right(self.offsets, top) - 1)
        pages = []
        while i < n and self.offsets[i] <= bottom:
            if self.offsets[i] + self.sizes[i][1] >= top:
                pages.append(i)
            i += 1
        return pages

    def render(self):
        """只繪製目前看得到的頁面,離開畫面的頁面就移除(長文件也不卡)。"""
        if not self.doc or not self.offsets:
            self.draw_empty_hint()
            return
        c = self.canvas
        top = c.canvasy(0)
        bottom = top + c.winfo_height()
        cw = max(c.winfo_width(), self.total_w)
        c.configure(scrollregion=(0, 0, cw, self.total_h))
        vis = self.visible_range(top, bottom)
        vis_set = set(vis)
        changed = False   # 這次有沒有新增或移除頁面(有的話選取框與搜尋框要重畫)
        for i in list(self.items):                 # 離開畫面的頁面:移除
            if i not in vis_set:
                c.delete(self.items.pop(i))
                changed = True
        for i in vis:
            off = self.offsets[i]
            if i not in self.items:                # 剛進入畫面:建立圖片
                img = self.page_image(i)
                self.items[i] = c.create_image(cw / 2, off, anchor="n", image=img, tags=f"p{i}")
                changed = True
            else:                                  # 本來就在畫面:只更新位置(視窗寬度可能變了)
                c.coords(self.items[i], cw / 2, off)
        # 頁面有變動或畫布寬度改變時,重畫選取框與搜尋框(新建立的頁面圖片會蓋住舊的標示)
        if changed or cw != self._draw_cw:
            self._draw_cw = cw
            if self.find_hits:
                self.draw_find()
            if self.sel:
                self.draw_selection()

    def draw_empty_hint(self):
        """尚未開啟檔案時,在畫面中央顯示操作提示。"""
        c = self.canvas
        x, y = c.winfo_width() / 2, c.winfo_height() / 2
        if c.find_withtag("hint"):   # 已經畫過就只更新位置與顏色,不重複建立
            c.coords("hint", x, y)
            c.itemconfigure("hint", fill=HINT_FG[self.mode])
        else:
            c.create_text(x, y, tags="hint", justify="center",
                          fill=HINT_FG[self.mode], font=("Microsoft JhengHei UI", 14),
                          text="尚未開啟 PDF\n\n按左上角「開啟」,或按 Ctrl+O,或把 PDF 檔案拖進來")

    def schedule_prefetch(self):
        """畫面停下來後,在背景預先畫好上下相鄰的頁面,捲過去時就不用等。"""
        if not self.items:
            return
        lo, hi = min(self.items), max(self.items)
        n = len(self.offsets)
        self._pf_queue = [p for p in (hi + 1, lo - 1, hi + 2, lo - 2) if 0 <= p < n]
        if self._pf_job is None:
            self._pf_job = self.root.after(60, self.prefetch_step)

    def prefetch_step(self):
        """每次只預先畫一頁,中間讓出時間給介面,所以不會卡住操作。"""
        self._pf_job = None
        if not self.doc:
            return
        total = sum(v[1] for v in self.cache.values())
        while self._pf_queue:
            p = self._pf_queue.pop(0)
            if (p, self.mode) in self.cache:
                continue
            if total > CACHE_BUDGET * 0.6:   # 記憶體用到六成就不再預先畫
                self._pf_queue.clear()
                return
            self.page_image(p)
            break
        if self._pf_queue:
            self._pf_job = self.root.after(30, self.prefetch_step)

    def poll(self):
        """定時(每 80 毫秒)檢查畫面是否有變動。拖曳捲軸時 tkinter 不會通知我們,所以要用輪詢。

        畫面(捲動位置與視窗大小)沒變就什麼都不做,所以平常幾乎不耗資源。
        """
        if self.doc:
            sig = (self.canvas.yview(), self.canvas.winfo_width(), self.canvas.winfo_height())
            if sig != self._view_sig:
                self._view_sig = sig
                self.render()
                self.update_page_indicator()
                self.schedule_prefetch()
        self.root.after(80, self.poll)
