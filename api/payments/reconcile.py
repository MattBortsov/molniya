"""Check card state independently from the browser."""
import time
from . import acquiring, config, store, notifications

def once(path):
    terminal,password=config.terminal()
    if not terminal or not password:
        return
    with store.transaction(path) as db:
        attempt=db.execute("""SELECT * FROM attempts WHERE terminal=? AND environment=? AND next_check<=?
            AND state IN ('creating','awaiting_card','unknown','confirmed') ORDER BY next_check LIMIT 1""",
            (terminal,config.mode(),store.now())).fetchone()
        if not attempt:
            return
        delay=3600 if attempt["state"]=="confirmed" else 60
        db.execute("UPDATE attempts SET next_check=? WHERE id=?",(store.now()+delay,attempt["id"]))
    try:
        if attempt["provider_payment_id"]:
            data=acquiring.call("GetState",{"PaymentId":attempt["provider_payment_id"]},terminal,password,config.mode())
            candidates=[data]
        else:
            data=acquiring.call("CheckOrder",{"OrderId":attempt["merchant_order_id"]},terminal,password,config.mode())
            candidates=data.get("Payments",[]) if data.get("Success") is True else []
        for result in candidates:
            if result.get("OrderId",attempt["merchant_order_id"])!=attempt["merchant_order_id"]:
                continue
            event=dict(result,OrderId=attempt["merchant_order_id"],TerminalKey=terminal,
                       Success=result.get("Success",data.get("Success")),ErrorCode=result.get("ErrorCode",data.get("ErrorCode","0")))
            store.apply_card_notification(path,event,terminal,password,verified=True)
    except Exception:
        # A failed lookup is ambiguous. Keep the existing attempt for retry.
        return

def run():
    while True:
        try:
            once(config.path())
            notifications.retry(config.path())
        except Exception:
            pass
        time.sleep(5)
