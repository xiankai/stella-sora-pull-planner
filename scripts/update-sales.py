#!/usr/bin/env python3
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TABLES = "https://raw.githubusercontent.com/Hiro420/StellaSoraData/main"
SALES_FILE = Path(__file__).resolve().parent.parent / "sales.js"
LANGUAGES = {
    "en": "EN/language/en_US",
    "ja": "JP/language/ja_JP",
    "ko": "KR/language/ko_KR",
    "zh-TW": "TW/language/zh_TW",
    "zh-CN": "CN/language/zh_CN",
}
EVENT_SALE_GROUP = 2
REAL_MONEY = 1
RETRY_WAITS_SECONDS = [5, 15, 30, 60]
CONTENT_KEYS = {
    "2": "dust", "3": "lumina", "4": "lumina", "502": "cerulean", "602": "gold",
    "503": "sprout", "603": "silver", "33903": "choiceBox",
}
PULL_KEYS = {"dust", "lumina", "cerulean", "gold"}


def is_temporary(error):
    return not isinstance(error, urllib.error.HTTPError) or error.code == 429 or error.code >= 500


def fetch(path):
    for wait in [*RETRY_WAITS_SECONDS, None]:
        try:
            with urllib.request.urlopen(f"{TABLES}/{path}.json", timeout=30) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
            if wait is None or not is_temporary(error):
                raise
            print(f"{path}: {error}; retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)


def safe(text):
    text = re.sub(r"\s+", " ", text).strip()
    if not text or len(text) > 120 or re.search(r"[<>&\"`{}\\]", text):
        raise SystemExit(f"refusing unexpected text in the game table: {text!r}")
    return text


def translated(texts, key):
    found = {lang: safe(table[key]) for lang, table in texts.items() if table.get(key)}
    if "en" not in found:
        raise SystemExit(f"no English text for {key}")
    return found


def to_sale_pack(pack, pack_texts, item_texts):
    contents, extras = {}, []
    for item, qty in json.loads(pack["Items"]).items():
        if item in CONTENT_KEYS:
            key = CONTENT_KEYS[item]
            contents[key] = contents.get(key, 0) + qty
        else:
            extras.append({"qty": qty, "name": translated(item_texts, f"Item.{item}.1")})
    return {
        "id": pack["Id"].removeprefix("pack."),
        "usd": f"{pack['CurrencyItemQty'] / 100:.2f}",
        "limit": pack["Stock"],
        "starts": pack["ListTime"],
        "ends": pack["DeListTime"],
        "contents": contents,
        "extras": extras,
        "name": translated(pack_texts, pack["DetailName"]),
    }


def is_unfinished_sale(pack, now):
    return (
        pack.get("GroupId") == EVENT_SALE_GROUP
        and pack.get("CurrencyType") == REAL_MONEY
        and pack.get("ListTime")
        and pack.get("DeListTime")
        and datetime.fromisoformat(pack["DeListTime"]) > now
    )


def read_sales():
    if not SALES_FILE.exists():
        return []
    return json.loads(SALES_FILE.read_text(encoding="utf-8").removeprefix("const SALES = ").rstrip().removesuffix(";"))


def write_sales(sales):
    rows = ",\n".join("  " + json.dumps(pack, ensure_ascii=False) for pack in sales)
    SALES_FILE.write_text(f"const SALES = [\n{rows}\n];\n", encoding="utf-8")


def main():
    now = datetime.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else datetime.now(timezone.utc)
    packs = fetch("EN/bin/MallPackage")
    if not any(pack.get("GroupId") == EVENT_SALE_GROUP for pack in packs.values()):
        raise SystemExit("the game table has no Event Sale packs; its layout has probably changed")
    unfinished = [pack for pack in packs.values() if is_unfinished_sale(pack, now)]
    pack_texts = {lang: fetch(f"{folder}/MallPackage") for lang, folder in LANGUAGES.items()}
    item_texts = {lang: fetch(f"{folder}/Item") for lang, folder in LANGUAGES.items()}
    sales = [to_sale_pack(pack, pack_texts, item_texts) for pack in unfinished]
    sales = [pack for pack in sales if PULL_KEYS & pack["contents"].keys()]
    sales.sort(key=lambda pack: (pack["starts"], float(pack["usd"]), pack["id"]))
    known = read_sales()
    if all(pack in known for pack in sales):
        print("no new Event Sale packs")
        return
    write_sales(sales)
    for pack in sales:
        print(f"- {pack['name']['en']}: US${pack['usd']}, limit {pack['limit']}, until {pack['ends']}")


if __name__ == "__main__":
    main()
