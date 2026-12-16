"""OCR(Windows 內建文字辨識):辨識、搜尋、選取、掃描頁編輯鎖定、復原、取消、存檔大小、錯誤訊息。
這台電腦沒有 Windows OCR 或沒有對應語言時,整組測試會自動略過。"""
import difflib
import os
import sys
import tempfile
import time
import unittest

import pymupdf as fitz

import pdfreader.ocr as ocr

from helpers import AppCase, make_digital, make_scan

TRUTH0 = "資料庫管理系統是用來儲存與管理大量資料的軟體,使用者可以透過查詢語言快速取得所需的資訊。"


def ocr_ready():
    """Windows OCR 是否可用(引擎能啟動,而且至少有一個辨識語言)。"""
    if sys.platform != "win32":
        return False
    work = tempfile.mkdtemp(prefix="pdfreader_probe_")
    eng = None
    try:
        eng = ocr.OcrEngine(work)
        t0 = time.time()
        while time.time() - t0 < 30:
            m = eng.poll()
            if m:
                return m.startswith("READY") and bool(m.split("|", 1)[1])
            time.sleep(0.05)
        return False
    except Exception:
        return False
    finally:
        if eng:
            eng.close()


@unittest.skipUnless(ocr_ready(), "這台電腦沒有可用的 Windows OCR")
class OcrTests(AppCase):
    def setUp(self):
        super().setUp()
        self.scan = make_scan(self.path("scan.pdf"))
        self.open_app(self.scan)

    def ocr_all(self):
        self.app.ocr_all_pages()
        self.root.update()

    def test_notice_and_recognize_all(self):
        """開啟掃描檔會出現提示列;辨識全文後有文字層、可搜尋、提示列收起,正確率合理。"""
        a = self.app
        self.assertTrue(a.ocr_bar.winfo_ismapped(), "掃描檔要顯示 OCR 提示列")
        self.assertEqual(a.doc[0].get_text().strip(), "")
        self.ocr_all()
        self.assertEqual(self.msgs, [])
        self.assertFalse(a.ocr_bar.winfo_ismapped())
        self.assertTrue(a.modified)
        self.assertTrue(all(a.is_ocr_page(i) for i in range(2)))
        self.assertEqual(len(a.doc[0].search_for("資料庫")), 1)
        self.assertEqual(len(a.doc[1].search_for("数据库")), 1)
        got = "".join(a.doc[0].get_text().split())
        self.assertGreater(difflib.SequenceMatcher(None, TRUTH0, got).ratio(), 0.9)

    def test_select_copy_and_edit_blocked(self):
        """OCR 後可以反白、複製;但改色、簡轉繁、刪除對掃描頁會被擋下並說明。"""
        a = self.app
        self.ocr_all()
        k = self.page_text(0).index("資料庫")
        self.select_chars(0, k, k + 2)
        self.assertEqual(a.selected_text(), "資料庫")
        a.copy_selection()
        self.root.update()
        self.assertEqual(self.root.clipboard_get(), "資料庫")
        n = len(a.undo_stack)
        self.msgs.clear()
        a.color_selection("#d32f2f")
        a.trad_selection()
        a.delete_selection()
        a.convert_current_page()
        a.convert_all_pages()
        self.assertEqual([m[1] for m in self.msgs], ["掃描頁無法修改文字"] * 5)
        self.assertEqual(len(a.undo_stack), n, "被擋下時不能留下多餘的復原紀錄")

    def test_undo_and_save_size(self):
        """復原可以撤掉辨識;存檔後字型被縮小(不會多出幾十 MB),重開仍可搜尋。"""
        a = self.app
        self.ocr_all()
        a.undo()
        self.root.update()
        self.assertEqual(a.doc[0].get_text().strip(), "")
        self.assertTrue(a.ocr_bar.winfo_ismapped(), "復原後又是沒有文字的掃描檔,提示列要回來")
        self.ocr_all()
        out = self.path("scan_ocr.pdf")
        a.path = out
        self.assertTrue(a._write(out))
        self.assertLess(os.path.getsize(out), 8_000_000, "沒有縮小字型的話檔案會多 20MB 以上")
        d = fitz.open(out)
        self.assertEqual(len(d[0].search_for("資料庫")), 1)
        a.load(out)
        self.root.update()
        self.assertFalse(a.ocr_bar.winfo_ismapped())
        self.assertTrue(a.is_ocr_page(0))
        a.ocr_current_page()
        self.assertIn("已經有文字", a.status.cget("text"))

    def test_cancel_keeps_finished_pages(self):
        """辨識到一半按取消:已完成的頁面保留,其餘不動。"""
        a = self.app
        orig = a.ocr_wait
        n = {"v": 0}

        def wait(eng, win, timeout=120):
            res = orig(eng, win, timeout)
            n["v"] += 1
            if n["v"] == 2:             # 第 1 頁辨識完(第 2 次等待)就取消
                a._ocr_cancel = True
            return res
        a.ocr_wait = wait
        a.ocr_all_pages()
        a.ocr_wait = orig
        self.assertTrue(a.doc[0].get_text().strip())
        self.assertEqual(a.doc[1].get_text().strip(), "")
        self.assertIn("已取消", a.status.cget("text"))

    def test_actions_blocked_during_ocr(self):
        """辨識進行中:開別的檔、存檔、復原、離開都被擋下,狀態不會錯亂。"""
        a = self.app
        other = make_digital(self.path("other.pdf"))
        orig = a.ocr_wait
        n = {"v": 0}
        seen = {}

        def wait(eng, win, timeout=120):
            res = orig(eng, win, timeout)
            n["v"] += 1
            if n["v"] == 2:
                seen["busy"] = a._busy
                a.load(other)
                a.undo()
                a.save()
                a.quit()
            return res
        a.ocr_wait = wait
        a.ocr_all_pages()
        a.ocr_wait = orig
        self.assertTrue(seen["busy"])
        self.assertEqual(os.path.basename(a.path), "scan.pdf")
        self.assertTrue(a.is_ocr_page(0) and a.is_ocr_page(1))
        self.assertFalse(a._busy)
        a.load(other)
        self.assertEqual(os.path.basename(a.path), "other.pdf")
        self.assertFalse(a.modified, "新開的檔案不能被誤標成已修改")

    def test_digital_page_not_needed(self):
        """已經有文字的檔案:不顯示提示列,按 OCR 只會說明不需要。"""
        a = self.app
        a.load(make_digital(self.path("d.pdf")))
        self.root.update()
        self.assertFalse(a.ocr_bar.winfo_ismapped())
        a.ocr_current_page()
        self.assertIn("已經有文字", a.status.cget("text"))
        a.ocr_all_pages()
        self.assertIn("沒有需要辨識", a.status.cget("text"))

    def test_missing_language_message(self):
        """指定這台電腦沒有的辨識語言:說明如何安裝,並列出目前可用的語言;文件不會被改。"""
        a = self.app
        a.v_ocr_lang.set("ja-JP")
        n = len(a.undo_stack)
        a.ocr_pages([0])
        err = [m for m in self.msgs if m[0] == "error"]
        self.assertTrue(err and "沒有可用的 OCR 語言" in err[-1][2] and "目前可用" in err[-1][2])
        self.assertEqual(len(a.undo_stack), n)
        self.assertFalse(a.modified)

    def test_engine_failure_shows_reason(self):
        """引擎啟動失敗時,錯誤訊息要包含引擎自己回報的原因,不能只說「無法啟動」。"""
        a = self.app
        old = ocr.PS_SERVER
        ocr.PS_SERVER = 'throw "boom test reason"\n'
        try:
            a.ocr_pages([0])
        finally:
            ocr.PS_SERVER = old
        err = [m for m in self.msgs if m[0] == "error"]
        self.assertTrue(err)
        self.assertIn("boom test reason", err[-1][2])
        self.assertIn("受限語言模式", err[-1][2])
        self.assertFalse(a._busy)
        self.assertFalse(a.modified)

    def test_rotated_page(self):
        """頁面有旋轉(圖片橫放、頁面轉 270 度):可以辨識與搜尋。"""
        a = self.app
        a.load(make_scan(self.path("rot.pdf"), rotate_page=0))
        self.root.update()
        a.ocr_pages([0])
        self.assertTrue(a.doc[0].search_for("資料庫"))


if __name__ == "__main__":
    unittest.main()
