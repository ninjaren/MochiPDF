"""設定檔:記住最近開啟、閱讀進度、閱讀模式、視窗大小。"""
import json
import os

# ---------- 設定檔(記住最近開啟、閱讀進度、閱讀模式、視窗大小)----------
# 放在 %APPDATA%\PDFReader\config.json;環境變數 PDFREADER_CONFIG 可指定其他位置(測試用)
CONFIG_FILE = os.environ.get("PDFREADER_CONFIG") or os.path.join(
    os.environ.get("APPDATA", os.path.expanduser("~")), "PDFReader", "config.json")


def load_config():
    """讀取設定檔;檔案不存在或壞掉時回傳預設值,不會讓程式當掉。"""
    try:
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            cfg = json.load(fh)
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception:
        cfg = {}
    cfg.setdefault("recent", [])       # 最近開啟的檔案路徑(新的在前)
    cfg.setdefault("pos", {})          # 各檔案上次讀到的位置:{路徑: {page, frac, zoom}}
    cfg.setdefault("mode", "light")    # 閱讀模式
    cfg.setdefault("size", "1200x900") # 視窗大小
    cfg.setdefault("ocr_lang", "auto") # OCR 辨識語言(auto = 優先繁體中文)
    return cfg


def save_config(cfg):
    """寫入設定檔(先寫暫存檔再替換,避免寫到一半當機把設定檔弄壞)。失敗就默默略過。"""
    try:
        os.makedirs(os.path.dirname(CONFIG_FILE), exist_ok=True)
        tmp = CONFIG_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, CONFIG_FILE)
    except Exception:
        pass


def path_key(p):
    """把路徑正規化成設定檔裡的鍵(同一個檔案不論大小寫、相對路徑都對應到同一筆紀錄)。"""
    return os.path.normcase(os.path.abspath(p))
