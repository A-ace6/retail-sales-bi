"""Rebuild the SQL warehouse, exports and Power BI project with Python 3.10+."""
import argparse
import csv
import hashlib
import io
import json
import sqlite3
import tempfile
import urllib.request
import zipfile
from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
URL = "https://maven-datasets.s3.amazonaws.com/Global+Electronics+Retailer/Global+Electronics+Retailer.zip"
SHA = "88aeab5778850f0c0d8598ff2a04f92854e5583fc98e0d5607ec8ad2c7e3eb24"
FIELDS = {
    "Sales": ["Order Number","Line Item","Order Date","CustomerKey","StoreKey","ProductKey","Quantity"],
    "Products": ["ProductKey","Category","Subcategory","Unit Price USD","Unit Cost USD"],
    "Customers": ["CustomerKey","Country"],
    "Stores": ["StoreKey","Country"],
}

@lru_cache(maxsize=None)
def iso_date(value):
    return datetime.strptime(value.strip(), "%m/%d/%Y").date().isoformat()

@lru_cache(maxsize=None)
def cents(value):
    amount = Decimal(value.strip().replace("$","").replace(",","")) * 100
    if amount != amount.to_integral_value():
        raise ValueError(f"Unexpected fractional cents: {value}")
    return int(amount)

def rows(archive, table):
    with archive.open(table + ".csv") as binary:
        yield from csv.DictReader(io.TextIOWrapper(binary, encoding="cp1252", newline=""))

def export(db, target, name, sql):
    cursor = db.execute(sql)
    with (target / (name + ".csv")).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow([c[0] for c in cursor.description])
        writer.writerows(cursor)

def run(source):
    build = ROOT / "build"
    results = ROOT / "results"
    build.mkdir(exist_ok=True)
    results.mkdir(exist_ok=True)
    payload = source.read_bytes() if source else urllib.request.urlopen(URL, timeout=90).read()
    if hashlib.sha256(payload).hexdigest() != SHA:
        raise ValueError("Source checksum mismatch. Verify the archive version.")
    with tempfile.TemporaryDirectory(dir=build) as staging:
        warehouse = Path(staging) / "retail.sqlite"
        db = sqlite3.connect(warehouse)
        db.create_function("iso_date", 1, iso_date)
        db.create_function("cents", 1, cents)
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            for table, fields in FIELDS.items():
                quoted = ",".join(f'"{f}" TEXT NOT NULL' for f in fields)
                raw = "raw_" + table.lower()
                db.execute(f"CREATE TABLE {raw} ({quoted})")
                params = ",".join("?" for _ in fields)
                db.executemany(f"INSERT INTO {raw} VALUES ({params})",
                               ([r[f].strip() for f in fields] for r in rows(archive, table)))
            prices = {r["ProductKey"]: cents(r["Unit Price USD"]) for r in rows(archive,"Products")}
            amounts, buyers, frequencies = 0, set(), {}
            for row in rows(archive,"Sales"):
                amounts += prices[row["ProductKey"]] * int(row["Quantity"])
                buyers.add(row["CustomerKey"])
                frequencies.setdefault(row["CustomerKey"],set()).add(row["Order Number"])
        db.executescript((ROOT/"sql/retail.sql").read_text(encoding="utf-8"))
        def scalar(sql):
            return db.execute(sql).fetchone()[0]
        checks = {
            "raw_lines": scalar("SELECT COUNT(*) FROM raw_sales"),
            "joined_lines": scalar("SELECT COUNT(*) FROM order_line"),
            "orders": scalar("SELECT COUNT(*) FROM orders"),
            "buyers": len(buyers), "independent_gmv_cents": amounts,
            "repeat_buyers": sum(len(o)>=2 for o in frequencies.values()),
            "first_order": scalar("SELECT MIN(order_date) FROM orders"),
            "last_order": scalar("SELECT MAX(order_date) FROM orders"),
            "p80_usd": scalar("SELECT MAX(p80_cents)/100.0 FROM customer_rfm")
        }
        validations = {
            "join_preserves_line_count": checks["raw_lines"] == checks["joined_lines"],
            "positive_lines": scalar("SELECT COUNT(*) FROM order_line WHERE qty<=0 OR gmv_cents<=0") == 0,
            "one_customer_date_channel_per_order": scalar("SELECT COUNT(*) FROM (SELECT order_id FROM order_line GROUP BY order_id HAVING COUNT(DISTINCT customer_id)>1 OR COUNT(DISTINCT order_date)>1 OR COUNT(DISTINCT channel)>1)") == 0,
            "order_count_matches_source": checks["orders"] == sum(map(len,frequencies.values())),
            "buyers_match_source": scalar("SELECT COUNT(*) FROM customer_rfm") == len(buyers),
            "repeat_buyers_match_source": scalar("SELECT repeat_buyers FROM overview") == checks["repeat_buyers"],
            "amount_reconciles_to_cent": all(scalar(f"SELECT SUM({col}) FROM {table}") == amounts for table,col in [("order_line","gmv_cents"),("orders","gmv_cents"),("customer_rfm","monetary_cents")]),
            "category_amount_reconciles": round(scalar("SELECT SUM(gmv_usd) FROM category_performance") * 100) == amounts,
            "segment_amount_reconciles": round(scalar("SELECT SUM(gmv_usd) FROM segments") * 100) == amounts,
            "month_amount_reconciles": round(scalar("SELECT SUM(gmv_usd) FROM monthly") * 100) == amounts,
        }
        if not all(validations.values()):
            raise ValueError(validations)
        for view in ["overview","monthly","category_performance","segments","high_value_customers"]:
            export(db, results, view, "SELECT * FROM " + view + (" ORDER BY month" if view=="monthly" else ""))
        export(db, results, "may_channels", (ROOT/"sql/may_review.sql").read_text(encoding="utf-8"))
        (results/"quality.json").write_text(json.dumps({**checks,"checks":validations},ensure_ascii=False,indent=2)+"\n",encoding="utf-8", newline="\n")
        from powerbi_build import generate
        generate(db, ROOT)
        db.commit()
        db.close()
        warehouse.replace(build/"retail.sqlite")
    print(f'Built {checks["orders"]:,} orders and {checks["joined_lines"]:,} lines. All reconciliation checks passed.')

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, help="Use a local copy of the pinned source ZIP")
    run(parser.parse_args().zip)
