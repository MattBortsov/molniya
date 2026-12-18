"""Private ledger maintenance: python -m payments.cli backup /path/to/backup."""
import argparse
import sqlite3
from contextlib import closing
from . import config, store, service

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["backup","health","confirm-transfer"])
    parser.add_argument("destination",nargs="?")
    parser.add_argument("--operation-id")
    parser.add_argument("--amount-kopecks",type=int)
    parser.add_argument("--operation-date")
    parser.add_argument("--operator")
    parser.add_argument("--checked",action="store_true")
    args=parser.parse_args()
    if args.action=="confirm-transfer":
        if not (args.destination and args.operation_id and args.amount_kopecks and
                args.operation_date and args.operator and args.checked):
            parser.error("specify invoice number, operation-id, amount-kopecks, operation-date, operator and --checked")
        try:
            number=int(args.destination.removeprefix("M-"))
        except ValueError:
            parser.error("specify invoice number M-000001")
        with closing(store.connect(config.path())) as db:
            invoice=db.execute("SELECT order_id FROM invoices WHERE number=?", (number,)).fetchone()
        if invoice is None:
            parser.error("invoice not found")
        service.confirm_transfer(config.path(),invoice["order_id"],{
            "operation_id":args.operation_id,"amount_kopecks":args.amount_kopecks,
            "operation_date":args.operation_date,"checked":True},args.operator)
        print("Transfer confirmed.")
        return
    with closing(store.connect(config.path())) as db:
        if args.action=="backup":
            if not args.destination:
                parser.error("backup requires a destination")
            with closing(store.connect(args.destination)) as dest:
                db.backup(dest)
        else:
            print(dict(db.execute("SELECT count(*) AS orders, sum(state='pending') AS pending FROM orders").fetchone()))
            print(dict(db.execute("SELECT count(*) AS undelivered FROM outbox WHERE sent_at IS NULL").fetchone()))

if __name__=="__main__":
    main()
