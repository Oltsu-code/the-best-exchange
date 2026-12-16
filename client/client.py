from dataclasses import dataclass
import random
import requests
import os 

@dataclass
class Client: 
    name: str
    uuid: int
    money: int

class Order: 
    ticker: str
    uuid: int

def generateUUID():
    return(random.randint(1, 5000))

def getClientCredentials():
    name = input("nimi: ")
    money = input("raha: ")

def order():
    order = Order(ticker, uuid)
    json_str = json.dumps(asdict(order))
    request = requests.post(os.environ[BROKER_URL], json_str)

def initClient(name, money):
    client = Client(name, generateUUID(), money)
    json_str = json.dumps(asdict(client))
    request = requests.post(os.environ[BROKER_URL], json_str)
