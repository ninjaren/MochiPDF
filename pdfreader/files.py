"""檔案:開啟 / 存檔 / 離開 / 最近開啟 / 閱讀進度。"""
import bisect
import os

from tkinter import filedialog
from tkinter import messagebox, simpledialog

import pymupdf as fitz

from .constants import MIN_ZOOM, MAX_ZOOM, MAX_RECENT
from .config import save_config, path_key
from .busy import guarded


class FileMixin:
    """檔案:開啟 / 存檔 / 離開 / 最近開啟 / 閱讀進度。"""

    # =====================================================================
    # 檔案:開啟 / 存檔 / 離開 / 最近開啟 / 閱讀進度
    # =====================================================================
    def confirm_discard(self):
        """若有未存檔的修改,詢問是否先存檔。回傳 True 表示可以繼續,False 表示使用者取消。"""
        if not self.modified:
            return True
        ans = messagebox.askyesnocancel("尚未存檔", "目前的修改尚未儲存,要先存檔嗎?")
        if ans is None:      # 按了「取消」
            return False
        if ans:              # 按了「是」:先存檔
            return self.save()
        return True          # 按了「否」:放棄修改

    @guarded
    def open_dialog(self):
        """跳出選檔視窗並開啟選到的 PDF;選檔視窗預設停在上次開啟檔案所在的資料夾。"""
        if not self.confirm_discard():
            return
        kw = {}
        last = self.path or (self.cfg["recent"][0] if self.cfg["recent"] else None)
        if last and os.path.isdir(os.path.dirname(last)):
            kw["initialdir"] = os.path.dirname(last)
        p = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf")], **kw)
        if p:
            self.load(p)

    @guarded
    def open_recent(self, path):
        """從「最近開啟」選單開啟檔案。"""
        if not self.confirm_discard():
            return
        if not os.path.exists(path):
            messagebox.showerror("找不到檔案", f"檔案已不存在:\n{path}")
            self.cfg["recent"] = [p for p in self.cfg["recent"] if p != path]
            save_config(self.cfg)
            self.rebuild_recent_menu()
            return
        self.load(path)

    @guarded
    def on_drop(self, e):
        """把檔案拖進視窗:開啟第一個 PDF。"""
        paths = [p for p in self.root.tk.splitlist(e.data) if p.lower().endswith(".pdf")]
        if not paths:
            self.set_status("只能開啟 PDF 檔案")
            return
        if self.confirm_discard():
            self.load(paths[0])

    def add_recent(self, path):
        """把檔案放到「最近開啟」的最前面(重複的會移到前面,最多保留 MAX_RECENT 個)。"""
        rest = [p for p in self.cfg["recent"] if path_key(p) != path_key(path)]
        self.cfg["recent"] = ([path] + rest)[:MAX_RECENT]
        save_config(self.cfg)
        self.rebuild_recent_menu()

    def rebuild_recent_menu(self):
        """依設定檔重建「檔案 → 最近開啟」子選單;已被刪除的檔案不列出。"""
        m = self.recent_menu
        m.delete(0, "end")
        files = [p for p in self.cfg["recent"] if os.path.exists(p)]
        if not files:
            m.add_command(label="(沒有紀錄)", state="disabled")
            return
        for n, p in enumerate(files, 1):
            folder = os.path.basename(os.path.dirname(p))
            m.add_command(label=f"{n}. {os.path.basename(p)}   ({folder})", command=lambda p=p: self.open_recent(p))
        m.add_separator()
        m.add_command(label="清除清單", command=self.clear_recent)

    def clear_recent(self):
        """清除「最近開啟」紀錄。"""
        self.cfg["recent"] = []
        save_config(self.cfg)
        self.rebuild_recent_menu()

    def save_position(self):
        """記住目前檔案讀到哪(頁碼、頁內位置、縮放),下次開同一份檔案會回到這裡。"""
        if not (self.doc and self.path and self.offsets):
            return
        top = self.canvas.canvasy(0)                                     # 目前畫面頂端的 y 座標
        p = max(0, bisect.bisect_right(self.offsets, top) - 1)           # 頂端落在第幾頁
        h = self.sizes[p][1]
        frac = min(max((top - self.offsets[p]) / h if h else 0, 0), 1)   # 該頁已經捲過的比例(0~1)
        d = self.cfg["pos"]
        k = path_key(self.path)
        d.pop(k, None)   # 先刪再放,讓最近讀的排在最後
        d[k] = {"page": p, "frac": round(frac, 4), "zoom": round(self.zoom, 3)}
        while len(d) > 200:   # 最多記 200 份檔案,超過就丟掉最舊的
            d.pop(next(iter(d)))

    def restore_position(self, pos):
        """捲動到先前記住的位置(頁碼與頁內比例;縮放倍率已在載入時先套用)。"""
        if not self.offsets:
            return
        p = min(max(int(pos.get("page", 0)), 0), len(self.offsets) - 1)
        y = self.offsets[p] + float(pos.get("frac", 0)) * self.sizes[p][1]
        self.canvas.yview_moveto(y / self.total_h)
        self.render()

    def open_bytes(self, data):
        """把位元組開成文件;若原檔有密碼,用開檔時輸入的密碼重新通過驗證(復原、存檔縮小字型時用)。"""
        d = fitz.open(stream=data, filetype="pdf")
        if d.needs_pass and self.password is not None:
            d.authenticate(self.password)
        return d

    def ask_password(self, doc, path):
        """受密碼保護的 PDF:跳出輸入框詢問密碼,直到正確或使用者取消。回傳密碼;取消回傳 None。"""
        name = os.path.basename(path)
        while True:
            pw = simpledialog.askstring("需要密碼", f"「{name}」受密碼保護,請輸入密碼:",
                                        show="*", parent=self.root)
            if pw is None:
                return None
            if doc.authenticate(pw):
                return pw
            messagebox.showerror("密碼錯誤", "密碼不正確,請再試一次。", parent=self.root)

    @guarded
    def load(self, path):
        """讀入指定的 PDF 並重置畫面;若以前讀過,會回到上次的位置與縮放。

        要確定新檔案真的讀得進來(含密碼驗證、頁面大小),才會換掉目前開著的檔案;
        中途失敗或取消時,畫面與狀態維持原樣。
        """
        path = os.path.abspath(path)   # 統一成絕對路徑(命令列可能傳進相對路徑)
        password = None
        try:
            with open(path, "rb") as fh:  # 先整份讀進記憶體再開啟,不會鎖住原檔,存檔時才不會衝突
                doc = fitz.open(stream=fh.read(), filetype="pdf")
            if doc.needs_pass:            # 受密碼保護:先問密碼
                password = self.ask_password(doc, path)
                if password is None:
                    return
            if len(doc) == 0:
                raise ValueError("這份 PDF 沒有任何頁面")
            dims = [(p.rect.width, p.rect.height) for p in doc]   # 每頁大小只在這裡算一次
        except Exception as ex:
            messagebox.showerror("無法開啟", str(ex))
            return
        self.save_position()   # 換檔之前,先記住上一份檔案讀到哪
        self.doc, self.path, self.password = doc, path, password
        self.modified = False
        self.undo_stack.clear()
        self.chars_cache.clear()
        self._ocr_pages.clear()
        self._fonts_added = False
        self.sel = None
        self.dims = dims
        pos = self.cfg["pos"].get(path_key(path))                  # 上次讀到的位置(沒讀過就是 None)
        if pos:
            self.zoom = min(max(float(pos.get("zoom", self.zoom)), MIN_ZOOM), MAX_ZOOM)
        self.canvas.configure(cursor="xterm")   # 開檔後滑鼠變成文字游標,提示可以反白選字
        self.canvas.yview_moveto(0)
        self.build_toc()
        self.layout()
        if pos:
            self.restore_position(pos)
        self.add_recent(path)
        self.set_status("已回到上次讀到的位置" if pos else "")
        self.update_page_indicator()
        self.find_refresh()
        self.check_scanned()   # 看起來是掃描檔就顯示 OCR 提示列

    @guarded
    def save(self):
        """存檔(覆蓋原檔)。尚無路徑時改走另存新檔。"""
        if not self.doc:
            return False
        if not self.path:
            return self.save_as()
        return self._write(self.path)

    @guarded
    def save_as(self):
        """另存新檔,成功後目前檔案改指向新路徑。"""
        if not self.doc:
            return False
        p = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")],
                                         initialfile=os.path.basename(self.path or "未命名.pdf"))
        if not p:
            return False
        if self._write(p):
            self.path = p
            self.add_recent(p)
            self.set_status()
            return True
        return False

    def _write(self, path):
        """把文件寫到指定路徑(壓縮並清理無用物件)。成功回傳 True。"""
        try:
            enc = {}
            if self.password is not None:
                # 開檔時輸入過密碼:文件在記憶體裡已是解開的狀態,存檔要重新加密,不能悄悄把密碼保護弄掉。
                # 原本的使用者密碼與擁有者密碼無法分開還原,所以兩者都用開檔時輸入的那組;原本的權限設定沿用。
                enc = dict(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=self.password,
                           owner_pw=self.password, permissions=self.doc.permissions)
            if self._fonts_added:
                data = self.shrink_fonts(self.doc.tobytes(garbage=3, deflate=True))   # 縮小字型要在未加密的資料上做
                if enc:
                    data = fitz.open(stream=data, filetype="pdf").tobytes(garbage=3, deflate=True, **enc)
            else:
                data = self.doc.tobytes(garbage=3, deflate=True, **enc)
            with open(path, "wb") as fh:
                fh.write(data)
        except Exception as ex:
            messagebox.showerror("存檔失敗", str(ex))
            return False
        self.modified = False
        self.set_status("已儲存")
        return True

    def shrink_fonts(self, data):
        """把寫入文字時嵌入的整套系統字型,縮成只保留用到的字(一套中文字型約 20MB,不縮小存檔會暴增)。

        在另一份複本上處理,不動目前正在使用的文件;失敗(例如沒裝 fontTools)就原封不動回傳。
        """
        try:
            tmp = self.open_bytes(data)
            tmp.subset_fonts()
            small = tmp.tobytes(garbage=3, deflate=True)
            ok = len(self.open_bytes(small)) == len(tmp)   # 確認縮完還能開、頁數沒變
            return small if ok and len(small) < len(data) else data
        except Exception:
            return data

    @guarded
    def quit(self):
        """關閉程式:先確認未存檔的修改,再記住閱讀進度、閱讀模式與視窗大小。"""
        if not self.confirm_discard():
            return
        self.save_position()
        self.cfg["mode"] = self.mode
        if self.root.state() == "normal":   # 最大化或全螢幕時不記大小
            self.cfg["size"] = f"{self.root.winfo_width()}x{self.root.winfo_height()}"
        save_config(self.cfg)
        self.root.destroy()
