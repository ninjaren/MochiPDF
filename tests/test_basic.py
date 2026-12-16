"""基本功能:空白啟動鎖定、選取複製、改字與復原、字型大小、搜尋、快取記憶體、復原快照上限。"""
import unittest

import pdfreader.editing as editing
from pdfreader.constants import CACHE_BUDGET

from helpers import AppCase, make_digital, make_mixed, make_styles


class StartupTests(AppCase):
    def test_empty_start_locks_buttons(self):
        """沒開檔時:不跳對話框、需要文件的按鈕全部鎖定;開檔後才解鎖。"""
        a = self.open_app()
        self.assertIsNone(a.doc)
        self.assertEqual(self.msgs, [])
        self.assertTrue(a.need_doc)
        self.assertTrue(all("disabled" in w.state() for w in a.need_doc))
        a.undo()                     # 沒開檔時按復原、存檔、縮放都不能當掉
        a.save()
        a.set_zoom(2.0)
        a.load(make_digital(self.path("a.pdf")))
        self.root.update()
        self.assertEqual(len(a.doc), 1)
        self.assertTrue(all("disabled" not in w.state() for w in a.need_doc))
        self.assertIn("disabled", a.undo_btn.state())   # 還沒修改過,復原仍鎖定


class SelectionEditTests(AppCase):
    def setUp(self):
        super().setUp()
        self.open_app(make_digital(self.path("a.pdf")))

    def test_select_copy(self):
        """滑鼠反白選到正確的字,Ctrl+C 能複製到剪貼簿。"""
        a = self.app
        k = self.page_text().index("软件")
        self.select_chars(0, k, k + 1)
        self.assertEqual(a.selected_text(), "软件")
        a.copy_selection()
        self.root.update()
        self.assertEqual(self.root.clipboard_get(), "软件")

    def test_trad_and_undo(self):
        """選取「软件」轉繁體 → 變成「軟體」,其餘不變;復原後回到原樣。"""
        a = self.app
        before = a.doc[0].get_text()
        k = self.page_text().index("软件")
        self.select_chars(0, k, k + 1)
        a.trad_selection()
        txt = a.doc[0].get_text()
        self.assertIn("軟體", txt)
        self.assertIn("这个", txt)
        self.assertTrue(a.modified)
        a.undo()
        self.assertEqual(a.doc[0].get_text(), before)

    def test_color_and_delete(self):
        """改色只改選到的字;刪除後後面的字會補上來。"""
        a = self.app
        k = self.page_text().index("很好用")
        self.select_chars(0, k, k + 2)
        a.color_selection("#d32f2f")
        spans = [s for b in a.doc[0].get_text("dict")["blocks"] if b.get("type") == 0
                 for l in b["lines"] for s in l["spans"]]
        red = [s["text"] for s in spans if s["color"] == 0xd32f2f]
        self.assertEqual("".join(red).replace("\xa0", ""), "很好用")
        k = self.page_text().index("很好用")   # 改色後文字順序可能變動(見下面的已知問題),所以重新找位置
        self.select_chars(0, k, k + 2)
        a.delete_selection()
        self.assertNotIn("很好用", a.doc[0].get_text())

    def test_reading_order_after_editing_line_end(self):
        """改了行尾的字之後,改寫的文字要接回同一行,閱讀順序仍是由左到右;選取範圍也能保留,可以連續操作。"""
        a = self.app
        k = self.page_text().index("很好用")
        self.select_chars(0, k, k + 2)
        a.color_selection("#d32f2f")
        self.assertIn("这个软件 abc 很好用", self.page_text())
        self.assertEqual(a.selected_text(), "很好用", "改色後選取範圍要保留")
        a.color_selection("#1565c0")                 # 連續再改一次顏色
        a.size_selection(2)                          # 再放大字號
        self.assertEqual(a.selected_text(), "很好用")
        self.assertIn("这个软件 abc 很好用", self.page_text())
        k = self.page_text().index("很好用")
        self.select_chars(0, k - 4, k + 2)           # 跨過「改寫的文字」與「原本的文字」一起複製
        a.copy_selection()
        self.root.update()
        self.assertEqual(self.root.clipboard_get(), "abc 很好用")

    def test_line_grouping_keeps_two_lines_separate(self):
        """上下兩行不會被誤接成一行;同一行被改寫成多段時仍只算一行(三擊選整行)。"""
        a = self.app
        chars, lines, _ = a.page_chars(0)
        before = len(lines)
        k = self.page_text().index("軟體") if "軟體" in self.page_text() else self.page_text().index("软件")
        self.select_chars(0, k, k + 1)
        a.trad_selection()
        self.assertEqual(len(a.page_chars(0)[1]), before, "改字後行數不應改變")
        e = self.event_at(0, self.page_text().index("很好用"))
        a.on_triple(e)
        self.assertEqual(a.selected_text(), "这个軟體 abc 很好用")

    def test_whole_page_convert(self):
        """本頁簡轉繁:兩行的簡體字都轉成繁體。"""
        a = self.app
        a.convert_current_page()
        txt = a.doc[0].get_text()
        self.assertIn("軟體", txt)
        self.assertIn("資料庫", txt)   # OpenCC 的台灣用詞:数据库 → 資料庫
        self.assertNotIn("软件", txt)


class FontSizeTests(AppCase):
    def test_enlarge_does_not_overlap(self):
        """把「Bold」放大兩次,右邊的字跟著平移,不會互相蓋住;刪掉後後面的字補上來。"""
        a = self.open_app(make_styles(self.path("s.pdf")))
        self.select_chars(0, 0, 3)
        a.size_selection(4)
        a.size_selection(4)
        self.assertEqual(a.selected_text(), "Bold")
        spans = [(s["text"], s["bbox"][0], s["bbox"][2], s["size"]) for b in a.doc[0].get_text("dict")["blocks"]
                 for l in b["lines"] for s in l["spans"]]
        bold = next(s for s in spans if s[0].startswith("Bold"))
        nxt = next(s for s in spans if "这个" in s[0] or "软" in s[0])
        self.assertGreater(bold[3], 20)
        self.assertGreaterEqual(nxt[1], bold[2] - 0.5)
        a.undo()
        a.undo()
        self.select_chars(0, 0, 4)
        a.delete_selection()
        first = [s for b in a.doc[0].get_text("dict")["blocks"] for l in b["lines"] for s in l["spans"]][0]
        self.assertAlmostEqual(first["bbox"][0], 72.0, delta=1.0)


class SearchTests(AppCase):
    def test_cross_variants_and_navigation(self):
        """簡繁互通:搜簡體「软件」連繁體「軟體」也找得到;關掉互通就只找得到字面相同的。
        (反過來用繁體「軟體」搜,不會找到簡體的「软件」,這是簡繁轉換不對稱的已知限制。)"""
        a = self.open_app(make_mixed(self.path("m.pdf")))
        a.open_find()
        a.find_var.set("软件")          # 簡體搜尋詞 → 會轉成「軟體」去找繁體那頁
        a.start_search()
        for _ in range(30):
            self.root.update()
        self.assertEqual(len(a.find_hits), 2)
        self.assertEqual({pg for pg, _ in a.find_hits}, {0, 1})
        a.find_nav(1)
        self.assertEqual(a.find_cur, 1)
        a.find_nav(1)
        self.assertEqual(a.find_cur, 0, "到最後一筆再下一筆要繞回第一筆")
        a.v_cross.set(False)
        a.start_search()
        for _ in range(30):
            self.root.update()
        self.assertEqual(len(a.find_hits), 1)
        a.close_find()


class ViewTests(AppCase):
    def test_cache_memory_budget(self):
        """放大到 400% 連續跳頁,頁面圖片快取總量不超過上限。"""
        a = self.open_app(make_digital(self.path("big.pdf"), pages=60))
        a.set_zoom(4.0)
        peak = 0
        for pg in range(0, 60, 3):
            a.goto_page(pg)
            a.render()
            peak = max(peak, sum(v[1] for v in a.cache.values()))
        self.assertLessEqual(peak, CACHE_BUDGET)
        self.assertGreater(peak, 0)


class UndoBudgetTests(AppCase):
    def test_undo_count_and_memory_limit(self):
        """復原快照:份數最多 10 份;總量超過上限時丟最舊的,但至少保留最近一份。"""
        a = self.open_app(make_digital(self.path("a.pdf")))
        for _ in range(15):
            a.snapshot()
        self.assertEqual(len(a.undo_stack), editing.MAX_UNDO)
        old = editing.UNDO_BUDGET
        editing.UNDO_BUDGET = 10        # 故意設得比一份快照還小
        try:
            a.snapshot()
            self.assertEqual(len(a.undo_stack), 1)
        finally:
            editing.UNDO_BUDGET = old


if __name__ == "__main__":
    unittest.main()
