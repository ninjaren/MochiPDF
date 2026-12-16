"""「處理中」保護:OCR、全文簡轉繁這類要跑一陣子的作業進行時,鎖住主視窗,避免使用者中途開別的檔、存檔或離開。"""
import contextlib
import functools

import tkinter as tk


def guarded(fn):
    """裝飾器:標記「處理中不可執行」的動作(開檔、存檔、復原、離開…)。
    處理中被觸發時什麼都不做,只在狀態列提示。"""
    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        if self._busy:
            self.set_status("處理中,請等它完成,或在進度視窗按「取消」")
            return None
        return fn(self, *args, **kwargs)
    return wrapper


@contextlib.contextmanager
def busy(reader, win):
    """進入「處理中」:標記忙碌,並讓進度視窗獨占滑鼠與鍵盤(模態),結束時一定會還原。"""
    reader._busy = True
    try:
        win.update()
        win.grab_set()             # 主視窗的點擊與快捷鍵都先被進度視窗擋下
    except tk.TclError:
        pass
    try:
        yield
    finally:
        reader._busy = False
        try:
            win.grab_release()
        except tk.TclError:
            pass
