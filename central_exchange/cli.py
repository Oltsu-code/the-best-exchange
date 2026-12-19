import db
import sys
import code
from models import Broker, Order, Stock, Trade


USAGE = (
    "commands: broker <NAME> | stock <TICKER> <NAME> [PRICE] | "
    "price <TICKER> <PRICE> | stocks | book <TICKER> | "
    "order <BROKER_ID> <REF> <TICKER> <BUY|SELL> <PRICE> <QUANTITY> | "
    "order-get <ORDER_ID> | cancel <ORDER_ID> | trades <TICKER>"
)


def main():
    db.init_db()
    args = sys.argv[1:]
    
    if args:
        cmd = args[0]
        if cmd == "broker" and len(args) == 2:
            broker = Broker.create(args[1])
            print(f"Broker ID: {broker.id}\nAPI key: {broker.api_key}")
        elif cmd == "stock" and len(args) in (3, 4):
            price = int(args[3]) if len(args) > 3 else 0
            print(Stock.create(args[1], args[2], price))
        elif cmd == "price" and len(args) == 3:
            s = Stock.get(args[1])
            if s:
                s.update_price(int(args[2]))
                print(s)
        elif cmd == "stocks":
            for s in Stock.all():
                print(s)
        elif cmd == "book" and len(args) == 2:
            print("BUYS:", Order.get_open(args[1], side="BUY"))
            print("SELLS:", Order.get_open(args[1], side="SELL"))
        elif cmd == "order" and len(args) == 7:
            order = Order.create(
                broker_id=int(args[1]),
                broker_order_ref=args[2],
                ticker=args[3],
                side=args[4].upper(),
                price=int(args[5]),
                quantity=int(args[6]),
            )
            print(
                f"Order {order.id}: {order.status}; "
                f"filled {order.filled_quantity}/{order.quantity}; "
                f"remaining {order.remaining_quantity}"
            )
            for trade in Trade.for_order(order.id):
                print("Trade:", trade)
        elif cmd == "order-get" and len(args) == 2:
            order = Order.get(int(args[1]))
            print(order if order else "Order not found")
        elif cmd == "cancel" and len(args) == 2:
            order = Order.get(int(args[1]))
            if order:
                order.cancel()
                print(order)
            else:
                print("Order not found")
        elif cmd == "trades" and len(args) == 2:
            for trade in Trade.recent(args[1]):
                print(trade)
        else:
            print(USAGE)
        return
    
    
    banner = (
    "Central Exchange REPL ready.\n"
    "Interactg with the central exchange"
    )
    code.interact(banner=banner, local={"db": db, "Stock": Stock, "Order": Order, "Broker": Broker, "Trade": Trade})
    
if __name__ == "__main__":
    main()
