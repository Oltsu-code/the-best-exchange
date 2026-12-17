from dataclasses import dataclass
import random
import requests
import os 
from uuid import UUID
from uuid import uuid4
import json
import asdict


@dataclass
class Client: 
    name: str
    uuid: UUID
    money: int

class Order: 
    ticker: str
    user_uuid: UUID

def generateUUID() -> str:
    return str(uuid4())

def getClientCredentials():
    name = input("nimi: ")
    password = input("password: ")
    money = input("raha: ")

    return [name, money, ]

def order():
    order = Order(ticker, UUID)
    json_str = json.dumps(asdict(order))
    request = requests.post(os.environ[BROKER_URL], json_str)

def initClient(name, money):
    client = Client(name, generateUUID(), money)
    json_str = json.dumps(asdict(client))
    request = requests.post(os.environ[BROKER_URL], json_str)
