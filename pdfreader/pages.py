"""頁面操作:刪除頁面(編輯列按鈕、在頁面上按右鍵)。"""
import tkinter as tk
from tkinter import messagebox

from .busy import guarded


class PagesMixin:
    """頁面操作:刪除頁面,以及頁數改變後的畫面更新。"""

    def page_at(self, x, y):
        """畫布視窗座標 (x, y) 落在哪一頁上(從 0 起算);點在頁面以外的空白處回傳 None。"""
        if not self.doc or not self.offsets:
            return None
        cx, cy = self.canvas.canvasx(x), self.canvas.canvasy(y)
        cw = max(self.canvas.winfo_width(), self.total_w)
        for i in self.visible_range(cy, cy):
            w = self.sizes[i][0]
            if abs(cx - cw / 2) <= w / 2:   # 頁面是水平置中的
                return i
        return None

    def on_right_click(self, e):
        """在頁面上按右鍵:跳出選單,可刪除游標所在的那一頁。"""
        i = self.page_at(e.x, e.y)
        if i is None or self._busy:
            return
        old = getattr(self, "page_menu", None)
        if old is not None:
            old.destroy()
        self.page_menu = m = tk.Menu(self.root, tearoff=0)
        m.add_command(label=f"刪除第 {i + 1} 頁…", command=lambda: self.delete_page(i),
                      state="normal" if len(self.doc) > 1 else "disabled")
        m.tk_popup(e.x_root, e.y_root)

    def delete_current_page(self):
        """刪除「目前頁」(工具列頁碼顯示的那一頁)。"""
        if self.doc:
            self.delete_page(self.current_page())

    @guarded
    def delete_page(self, i):
        """確認後刪除第 i 頁(從 0 起算)。可以復原,存檔後才會寫進檔案。"""
        if not self.doc or not 0 <= i < len(self.doc):
            return False
        if len(self.doc) <= 1:
            messagebox.showinfo("無法刪除", "PDF 至少要保留一頁。")
            return False
        if not messagebox.askyesno("刪除頁面", f"確定要刪除第 {i + 1} 頁嗎?(共 {len(self.doc)} 頁)\n\n"
                                             "刪除後可以按 Ctrl+Z 復原,存檔後才會寫進檔案。"):
            return False

        self.snapshot()   # 刪除前先存一份,方便復原
        try:
            # 目錄裡指向這一頁的項目要拿掉,否則點了會跳到錯的地方
            dead = {n for n, item in enumerate(self.doc.get_toc(simple=True)) if item[2] == i + 1}
            self.doc.delete_page(i)   # 指向這一頁的頁面連結會一併移除
            if dead:
                self.remove_toc_entries(dead)
        except Exception as ex:
            self.doc = self.open_bytes(self.undo_stack.pop())   # 做到一半失敗:還原成刪除前
            self.reload_pages()
            messagebox.showerror("刪除失敗", str(ex))
            return False

        self.modified = True
        self.reload_pages()
        self.goto_page(min(i, len(self.doc) - 1))   # 停在遞補上來的那一頁
        self.update_page_indicator()
        self.set_status(f"已刪除第 {i + 1} 頁(記得存檔)")
        return True

    def remove_toc_entries(self, dead):
        """移除目錄中第 dead 個(集合)項目;被移除項目底下的子項目保留,並往上提一層。"""
        keep, gone, level = [], [], 0   # gone:目前仍在「上層」的已移除項目的原始層級
        for n, item in enumerate(self.doc.get_toc(simple=False)):
            original = item[0]
            while gone and gone[-1] >= original:
                gone.pop()
            if n in dead:
                gone.append(original)
                continue
            item[0] = min(original - len(gone), level + 1)   # 目錄層級一次只能往下一層
            level = item[0]
            keep.append(item)
        self.doc.set_toc(keep)

    def reload_pages(self):
        """頁數或整份文件換掉後(刪除頁面、復原):清掉以頁碼為索引的快取並重畫。"""
        self.dims = [(p.rect.width, p.rect.height) for p in self.doc]
        self.chars_cache.clear()
        self._ocr_pages.clear()
        self.clear_selection()
        self.layout()
        self.build_toc()
        self.check_scanned()
        self.find_refresh()
        self.update_page_indicator()
