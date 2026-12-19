import requests
import os
from pydantic import BaseModel
from dataclasses import dataclass, asdict

@dataclass 
class Order(BaseModel): 
    ticker: str
    money: float
    quantity: int
    type: str

HEADERS = {"Exchange-API-Key": os.environ["EXCHANGE_API_KEY"]}

def order(order):
    request_resonse = requests.post(url, json=asdict(order), headers=HEADERS)

