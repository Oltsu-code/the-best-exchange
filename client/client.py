from dataclasses import dataclass, asdict
import os
from uuid import uuid4
import requests

@dataclass
class Client: 
    name: str
    uuid: str
    money: int
    password: str

@dataclass
class Order: 
    ticker: str
    user_uuid: str
    type: str

def generateUUID() -> str:
    return str(uuid4())

def getClientCredentials():
    name = input("nimi: ")
    password = input("password: ")
    money = input("raha: ")
    return [name, money, password]

HEADERS = {"Broker-API-Key": os.environ["BROKER_API_KEY"]}

def initClient() -> Client: 
    name, money, password = getClientCredentials()
    client = Client(name, generateUUID(), int(money), password)
    url = f"{os.environ['BROKER_URL']}/user/new"
    request_response = requests.post(url, json=asdict(client), headers=HEADERS)

    request_response.raise_for_status()
    print("Server confirmed:", request_response.json())
    return client

def order(ticker: str, user_uuid: str):
    new_order = Order(ticker, user_uuid)
    url = f"{os.environ['BROKER_URL']}/user/buy"
    request_response = requests.post(url, json=asdict(new_order), headers=HEADERS)

    request_response.raise_for_status()
    print("Order confirmed:", request_response.json())
    return request_response
