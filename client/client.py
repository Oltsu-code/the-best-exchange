from dataclasses import dataclass, asdict
import os
from uuid import uuid4
import requests

@dataclass
class Client: 
    name: str           # Client Name
    uuid: str           # Client UUID
    money: int          # Client Money
    password: str       # Client Password

@dataclass
class Order:
    ticker: str         # Order Ticker
    user_uuid: str      # User UUID
    quantity: int       # Share quantity
    price: int          # Price of Ticker

@dataclass          
class signInRequest:
    name: str           # Name of user
    password: str       # Password of user

def generateUUID() -> str:
    return str(uuid4())

def getClientCredentials():
    name = input("nimi: ")
    password = input("password: ")
    money = input("raha: ")
    return [name, money, password]

# Don't have to manually load env
from dotenv import load_dotenv
load_dotenv()

HEADERS = {"Broker-API-Key": os.environ["BROKER_API_KEY"]}

def initClient() -> Client | None: 
    name, money, password = getClientCredentials()
    try:
        money = int(money)
    except ValueError:
        print("Money must be a whole number.")
        return None

    client = Client(name, generateUUID(), money, password)
    url = f"{os.environ['BROKER_URL']}/user/new"
    try:
        r = requests.post(url, json=asdict(client), headers=HEADERS, timeout=10)
    except requests.exceptions.RequestException:
        print("Can't reach the broker. Is it running?")
        return None

    if not r.ok:
        print("Error:", r.text)
        return None

    print("Account created.")
    return client

def signInClient() -> Client | None:
    name = input("Name: ")
    password = input("Password: ")
    url = f"{os.environ['BROKER_URL']}/user/signin"
    try:
        r = requests.post(url, json=asdict(signInRequest(name, password)), headers=HEADERS, timeout=10)
    except requests.exceptions.RequestException:
        print("Can't reach the broker. Is it running?")
        return None

    if r.status_code == 401:
        print("Wrong name or password.")
        return None
    if not r.ok:
        print("Error:", r.text)
        return None

    data = r.json()
    print("Signed in as", data["name"])
    return Client(data["name"], data["uuid"], int(data["money"]), password)

def order(ticker: str, user_uuid: str, side: str, quantity: int, price: int):
    new_order = Order(ticker, user_uuid, quantity, price)
    url = f"{os.environ['BROKER_URL']}/user/{side.lower()}"
    r = requests.post(url, json=asdict(new_order), headers=HEADERS) 
    if not r.ok:
        print("Error:", r.json().get("detail", r.text))
        return
    data = r.json()
    print(f"{side} order #{data['order_id']}: {data['status']}, filled {data['filled_quantity']}/{data['quantity']} @ {data['price']}") # print the order for debugging

def showMoney(user_uuid: str):
    url = f"{os.environ['BROKER_URL']}/user/{user_uuid}/money"
    r = requests.get(url, headers=HEADERS)
    r.raise_for_status()
    print("Money:", r.json()["money"])

def showHoldings(user_uuid: str):
    url = f"{os.environ['BROKER_URL']}/user/{user_uuid}/holdings"
    r = requests.get(url, headers=HEADERS)
    r.raise_for_status()
    holdings = r.json()
    if not holdings:
        print("You own no stocks.")
        return
    for h in holdings:
        print(h["ticker"], h["quantity"])

def showOrders(user_uuid: str):
    url = f"{os.environ['BROKER_URL']}/user/{user_uuid}/orders"
    r = requests.get(url, headers=HEADERS)
    r.raise_for_status()
    orders = r.json()
    if not orders:
        print("You have no orders.")
        return
    for o in orders:
        id, side, ticker = o["id"], o["side"], o["ticker"]
        filled, qty, price, status = o["settled_quantity"], o["quantity"], o["price"], o["status"]
        print(f"#{id} {side} {ticker} {filled}/{qty} @ {price} {status}")

def listStocks():
    response = requests.get(f"{os.environ['EXCHANGE_URL']}/api/v1/stocks")
    response.raise_for_status()
    stocks = response.json()
    if not stocks:
        print("No stocks listed.")
        return
    for s in stocks:
        print(s["ticker"], s["name"], s["last_price"])

HELP_TEXT = """Commands:
  LS                           list stocks
  BUY <TICKER> <QTY> <PRICE>   buy stock
  SELL <TICKER> <QTY> <PRICE>  sell stock
  MONEY                        show your money
  HOLDINGS                     show stocks you own
  ORDERS                       show your orders
  HELP                         show this list
  QUIT                         exit"""

def main():
    client = None
    while client is None:
        choice = input("Sign in or Create account? [S/C] ").strip().upper()
        if choice == "C":
            client = initClient()
        elif choice == "S":
            client = signInClient()
        else:
            print("Type S or C.")
    print("Type HELP for commands.")

    while True:
        parts = input(client.name + "> ").strip().upper().split()
        if not parts:
            continue
        cmd = parts[0]

        if cmd == "LS":
            listStocks()
        elif cmd in ("BUY", "SELL"):
            try:
                _, ticker, qty, price = parts
                qty = int(qty)
                price = int(price)
            except ValueError:
                print(f"Usage: {cmd} <TICKER> <QTY> <PRICE>")
                continue
            order(ticker, client.uuid, cmd, qty, price)

        elif cmd == "MONEY":
            showMoney(client.uuid)

        elif cmd == "HOLDINGS":
            showHoldings(client.uuid)

        elif cmd == "ORDERS":
            showOrders(client.uuid)

        elif cmd == "HELP":
            print(HELP_TEXT)

            
        elif cmd == "QUIT":
            break
        else:
            print("Unknown command. Type HELP for the list.")
    return
            

main()