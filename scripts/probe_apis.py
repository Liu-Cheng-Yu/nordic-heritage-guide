"""終端機一鍵測試全系統 9 項外部 API 連線與 8 個 JSON 檔狀態。

使用方式：
    python scripts/probe_apis.py
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import server
from app.adapters import probe_all_apis


def main():
    app = server.App()
    print("=== 外部 API 即時連線測試 ===")
    for r in probe_all_apis(app):
        print(f"[{r['status']:12s}] {r['ms']:4d}ms  {r['name']:28s}  {r['detail']}")
    print("\n=== 專案 JSON 檔案連結狀態 ===")
    for f in app.admin.json_files_status():
        st = "OK" if f["exists"] else "MISSING"
        extra = f" (史料 {f['histories']})" if f["histories"] else ""
        print(f"[{st:7s}] {f['file']:28s}  {f['records']:3d} 筆{extra}  {f['size']/1024:6.1f} KB")


if __name__ == "__main__":
    main()
