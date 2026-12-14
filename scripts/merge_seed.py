"""將 data/seed/places_*.json 合併並驗證為 data/places.json。

使用方式：
    python scripts/merge_seed.py
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.domain import HeritageAdminService
from app.entities import COUNTRY_CODES, PLACE_FIELDS, HISTORY_FIELDS


def main():
    seed_dir = ROOT / "data" / "seed"
    merged = []
    seen_ids = set()
    seen_hids = set()
    errors = []

    for code in COUNTRY_CODES:
        path = seed_dir / f"places_{code}.json"
        if not path.exists():
            errors.append(f"缺少檔案：{path}")
            continue
        items = json.loads(path.read_text(encoding="utf-8"))
        h_count = sum(len(x.get("histories", [])) for x in items)
        print(f"[{code}] {len(items)} 處景點，{h_count} 筆史料")
        for item in items:
            pid = item.get("id", "")
            if pid in seen_ids:
                errors.append(f"重複的景點 id：{pid}")
            seen_ids.add(pid)
            if item.get("country") != code:
                errors.append(f"{pid}: country={item.get('country')} 與檔名 {code} 不符")
            ve = HeritageAdminService.validateData(item)
            if ve:
                errors.append(f"{pid}: {ve}")
            hs = item.get("histories") or []
            if not hs:
                errors.append(f"{pid}: 缺少 histories")
            for h in hs:
                hid = h.get("id", "")
                if hid in seen_hids:
                    errors.append(f"重複的史料 id：{hid}")
                seen_hids.add(hid)
                for fn, _, req, _ in HISTORY_FIELDS:
                    if req and fn not in ("place_id",) and not str(h.get(fn) or "").strip():
                        errors.append(f"{hid or pid}: 史料缺少必填欄位 {fn}")
            merged.append(item)

    print(f"\n總計：{len(merged)} 處景點、{len(seen_hids)} 筆史料、錯誤 {len(errors)} 項")
    if errors:
        for e in errors[:30]:
            print("  ERROR:", e)
        sys.exit(1)

    out_path = ROOT / "data" / "places.json"
    out_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已寫入：{out_path}")


if __name__ == "__main__":
    main()
