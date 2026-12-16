"""搜尋文字(Ctrl+F):簡繁互通、分批搜尋、標示與跳到上下一筆。"""
from .deps import _S2T, _S2T_PLAIN, _T2S
from .constants import FIND_FILL, FIND_CUR


class SearchMixin:
    """搜尋文字(Ctrl+F):簡繁互通、分批搜尋、標示與跳到上下一筆。"""

    # =====================================================================
    # 搜尋文字(Ctrl+F)
    # =====================================================================
    def open_find(self, _e=None):
        """開啟搜尋列。若目前選了一小段文字,會自動帶入輸入框。"""
        if not self.doc:
            return
        if not self.find_bar.winfo_ismapped():
            self.find_bar.pack(side="top", fill="x", before=self.status)
        if self.sel:
            t = self.selected_text().replace("\n", "")
            if 0 < len(t) <= 40:
                self.find_var.set(t)   # 內容改變會自動觸發搜尋
        self.find_entry.focus_set()
        self.find_entry.selection_range(0, "end")
        if self.find_var.get():
            self.start_search()

    def close_find(self):
        """關閉搜尋列並清掉標示。"""
        self.find_bar.pack_forget()
        self.clear_find()
        self.canvas.focus_set()

    def clear_find(self):
        """清掉搜尋結果與畫面上的標示,並取消進行中的搜尋。"""
        self._find_gen += 1   # 讓進行中的搜尋作廢
        if self.find_job:
            self.root.after_cancel(self.find_job)
            self.find_job = None
        self.find_hits, self.find_by_page, self.find_cur = [], {}, -1
        self.canvas.delete("find")
        self.find_label.configure(text="")

    def find_refresh(self):
        """文件內容改變(開新檔、編輯、復原)後:搜尋列開著就重新搜尋,否則清掉結果。"""
        if self.find_bar.winfo_ismapped() and self.find_var.get().strip() and self.doc:
            self.start_search()
        else:
            self.clear_find()

    def schedule_search(self):
        """輸入框內容改變後,等 0.25 秒沒再打字才開始搜尋(避免每打一個字就搜一次)。"""
        if self.find_job:
            self.root.after_cancel(self.find_job)
        self.find_job = self.root.after(250, self.start_search)

    def start_search(self):
        """開始搜尋整份文件。

        搜尋順序:從目前所在的頁面往後找,到尾端再接回開頭,所以第一筆結果就是離你最近的。
        「簡繁互通」開啟時,會同時用簡體、繁體(轉字與轉詞)的寫法去比對。
        每次只處理一批頁面,中間讓出時間給介面,所以大檔案搜尋時視窗也不會卡住。
        """
        q = self.find_var.get().strip()
        self.clear_find()
        if not q or not self.doc:
            return
        variants = [q]
        if self.v_cross.get() and _S2T is not None:
            for conv in (_S2T_PLAIN, _S2T, _T2S):
                v = conv.convert(q)
                if v not in variants:
                    variants.append(v)
        n = len(self.doc)
        cur = self.current_page()
        self._find_pages = list(range(cur, n)) + list(range(0, cur))
        self._find_pos = 0
        self._find_variants = variants
        self.find_label.configure(text="搜尋中…")
        self.find_batch(self._find_gen)

    def find_batch(self, gen):
        """處理下一批頁面(每批 25 頁),把找到的結果加進清單;還沒搜完就排程繼續。"""
        if gen != self._find_gen:   # 已經有新的搜尋,這個作廢
            return
        pages = self._find_pages[self._find_pos:self._find_pos + 25]
        self._find_pos += len(pages)
        for pg in pages:
            found = {}
            for v in self._find_variants:
                for r in self.doc[pg].search_for(v):
                    found.setdefault(tuple(round(x) for x in r), r)   # 不同寫法找到同一個位置時只留一筆
            for r in sorted(found.values(), key=lambda r: (r.y0, r.x0)):
                self.find_by_page.setdefault(pg, []).append((len(self.find_hits), r))
                self.find_hits.append((pg, r))
        done = self._find_pos >= len(self._find_pages)
        if self.find_hits and self.find_cur == -1:
            self.find_cur = 0
            self.show_hit()                 # 第一筆結果一出來就跳過去
        else:
            self.draw_find()
            self.update_find_label(done)
        if not done:
            self.find_job = self.root.after(5, lambda: self.find_batch(gen))
        else:
            self.find_job = None
            self.update_find_label(True)

    def update_find_label(self, done=True):
        """更新搜尋列上的「第幾筆 / 共幾筆」。"""
        n = len(self.find_hits)
        if n == 0:
            self.find_label.configure(text="找不到" if done else "搜尋中…")
        else:
            self.find_label.configure(text=f"{self.find_cur + 1} / {n}" + ("" if done else "…"))

    def find_nav(self, step):
        """跳到下一筆(step=1)或上一筆(step=-1)搜尋結果,到頭會繞回另一端。"""
        if not self.doc:
            return
        if not self.find_hits:
            if self.find_var.get().strip():
                self.start_search()
            return
        self.find_cur = (self.find_cur + step) % len(self.find_hits)
        self.show_hit()

    def show_hit(self):
        """把目前這一筆搜尋結果捲動到畫面上方三分之一處,並重畫標示。"""
        pg, r = self.find_hits[self.find_cur]
        y = self.offsets[pg] + r.y0 * self.zoom
        self.canvas.yview_moveto(max(0.0, y - self.canvas.winfo_height() / 3) / self.total_h)
        self.render()
        self.draw_find()
        self.update_find_label(self._find_pos >= len(self._find_pages))

    def draw_find(self):
        """在畫布上標示搜尋結果(黃色),目前這一筆用橘色。只畫目前看得到的頁面。"""
        c = self.canvas
        c.delete("find")
        if not self.find_hits:
            return
        cw = max(c.winfo_width(), self.total_w)
        for pg in self.items:
            x0 = cw / 2 - self.sizes[pg][0] / 2   # 該頁左邊界
            off = self.offsets[pg]
            for idx, r in self.find_by_page.get(pg, ()):
                c.create_rectangle(x0 + r.x0 * self.zoom, off + r.y0 * self.zoom,
                                   x0 + r.x1 * self.zoom, off + r.y1 * self.zoom,
                                   fill=FIND_CUR if idx == self.find_cur else FIND_FILL,
                                   stipple="gray50", outline="", tags="find")
        if c.find_withtag("sel"):
            c.tag_raise("sel")   # 選取的反白蓋在搜尋標示上面
