import db
import sys
import code
from models import Broker, Order, Stock, Trade

try: 
    db.init_db
except:
    print("Could not init the db")
    
def main():
    args = sys.argv[1:]
    
    if args:
        cmd = args[0]
        if cmd == "stock" and len(args) >= 3:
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
        else:
            print("Commands: stock <TICKER> <NAME> [PRICE] | price <TICKER> <PRICE> | stocks | book <TICKER>")
        return
    
    
    banner = (
    "Central Exchange REPL ready.\n"
    "Interactg with the central exchange"
    )
    code.interact(banner=banner, local={"db": db, "Stock": Stock, "Order": Order, "Broker": Broker, "Trade": Trade})
    
if __name__ == "__main__":
    main()
