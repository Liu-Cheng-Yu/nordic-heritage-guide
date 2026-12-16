"""設定載入與儲存：config.json（不存在時自動由 config.example.json 複製）＋環境變數覆寫。

環境變數（優先於 config.json）：
    GEMINI_API_KEY        -> gemini.api_key
    GEMINI_MODEL          -> gemini.model
    GOOGLE_MAPS_API_KEY   -> google_maps.api_key
    PORT                  -> server.port
"""
import copy
import json
import os
import shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
STATIC_DIR = os.path.join(ROOT, "static")
CONFIG_PATH = os.path.join(ROOT, "config.json")
EXAMPLE_PATH = os.path.join(ROOT, "config.example.json")
ENV_PATH = os.path.join(ROOT, ".env")


def _load_dotenv(path=ENV_PATH):
    """零相依讀取專案根目錄 .env 檔（不覆寫系統既有環境變數）。"""
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            k, v = k.strip(), v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
                v = v[1:-1]
            if k and k not in os.environ and v != "":
                os.environ[k] = v


_load_dotenv()
DB_PATH = os.environ.get("HERITAGE_DB") or os.path.join(DATA_DIR, "heritage.db")

ENV_MAP = {
    "HOST": ("server", "host"),
    "GEMINI_API_KEY": ("gemini", "api_key"),
    "GEMINI_MODEL": ("gemini", "model"),
    "GOOGLE_MAPS_API_KEY": ("google_maps", "api_key"),
    "MYMEMORY_EMAIL": ("translation", "mymemory_email"),
    "DEFAULT_ADMIN_USER": ("security", "default_admin_user"),
    "DEFAULT_ADMIN_PASSWORD": ("security", "default_admin_password"),
    "ADMIN_PATH": ("security", "admin_path"),
}
INT_ENV_MAP = {
    "PORT": ("server", "port"),
    "GEMINI_MONTHLY_LIMIT": ("gemini", "monthly_call_limit"),
    "GOOGLE_MAPS_MONTHLY_LIMIT": ("google_maps", "monthly_call_limit"),
}


def _deep_merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config():
    with open(EXAMPLE_PATH, encoding="utf-8") as f:
        defaults = json.load(f)
    if not os.path.exists(CONFIG_PATH):
        shutil.copyfile(EXAMPLE_PATH, CONFIG_PATH)
    with open(CONFIG_PATH, encoding="utf-8") as f:
        user_cfg = json.load(f)
    cfg = _deep_merge(defaults, user_cfg)
    for env, (sec, key) in ENV_MAP.items():
        if os.environ.get(env):
            cfg.setdefault(sec, {})[key] = os.environ[env]
    for env, (sec, key) in INT_ENV_MAP.items():
        if os.environ.get(env):
            cfg.setdefault(sec, {})[key] = int(os.environ[env])
    return cfg


CONFIG = load_config()


def get(section, key, default=None):
    return CONFIG.get(section, {}).get(key, default)


def mask_tail(val):
    s = str(val or "").strip()
    if not s:
        return ""
    return "…" + s[-4:] if len(s) >= 4 else "****"


def public_config():
    """供後台檢視的安全版設定：絕不回傳密碼與完整金鑰，金鑰僅回傳 *_set 與末 4 碼。"""
    c = copy.deepcopy(CONFIG)
    c["gemini"]["api_key_set"] = bool(c["gemini"].get("api_key"))
    c["gemini"]["api_key_tail"] = mask_tail(c["gemini"].get("api_key"))
    c["gemini"].pop("api_key", None)
    c["google_maps"]["api_key_set"] = bool(c["google_maps"].get("api_key"))
    c["google_maps"]["api_key_tail"] = mask_tail(c["google_maps"].get("api_key"))
    c["google_maps"].pop("api_key", None)
    c.get("security", {}).pop("default_admin_password", None)
    return c


def update_config(patch):
    """由後台安全更新允許的設定項目並寫回 config.json（即時生效，免重啟）。"""
    allowed = {
        "gemini": ("api_key", "model", "monthly_call_limit"),
        "google_maps": ("api_key", "monthly_call_limit"),
        "osrm": ("walking_url", "driving_url"),
        "transit_open": ("entur_graphql_url", "entur_client_name"),
        "geocoding": ("nominatim_url",),
        "exchange_rate": ("api_url",),
        "translation": ("mymemory_email",),
        "http": ("timeout_seconds", "user_agent"),
    }
    with open(CONFIG_PATH, encoding="utf-8") as f:
        disk = json.load(f)
    with open(EXAMPLE_PATH, encoding="utf-8") as f:
        disk = _deep_merge(json.load(f), disk)

    for sec, keys in allowed.items():
        if sec not in (patch or {}) or not isinstance(patch[sec], dict):
            continue
        for k in keys:
            if k not in patch[sec]:
                continue
            val = patch[sec][k]
            # 若前端送來遮罩值（含 … 或全 *）表示不修改該金鑰
            if k == "api_key" and isinstance(val, str) and ("…" in val or (val and set(val) == {"*"})):
                continue
            if k in ("monthly_call_limit", "timeout_seconds"):
                val = max(0, int(val))
            disk.setdefault(sec, {})[k] = val

    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(disk, f, ensure_ascii=False, indent=2)
    CONFIG.clear()
    CONFIG.update(load_config())
    return public_config()
