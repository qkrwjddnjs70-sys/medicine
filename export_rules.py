"""engine.py·pairing.py의 규칙 상수를 web/data/rules.json으로 내보낸다 (JS 판정 로직이 읽음).
규칙을 고치면 python export_rules.py 로 다시 생성."""
import json
import os

import engine
import pairing

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "data", "rules.json")
os.makedirs(os.path.dirname(OUT), exist_ok=True)
rules = {
    "drugDailyMaxMg": engine.DRUG_DAILY_MAX_MG,
    "classNames": engine.CLASS_NAMES,
    "supplementUL": {k: list(v) for k, v in engine.SUPPLEMENT_UL.items()},
    "ingrAlias": engine.INGR_ALIAS,
    "drugNutrient": engine.DRUG_NUTRIENT,
    "alternatives": engine.ALTERNATIVES,
    "searchAlias": engine.SEARCH_ALIAS,
    "pairing": pairing.RULES,
}
with open(OUT, "w", encoding="utf-8") as f:
    json.dump(rules, f, ensure_ascii=False, indent=1)
print("wrote", OUT, os.path.getsize(OUT), "bytes")
