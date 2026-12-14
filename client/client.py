from dataclasses import dataclass
import random

@dataclass
class Client: 
    name: str
    uuid: int
    money: int

def initClient(name, money):
    client = Client(name, generateUUID(), money)


def generateUUID():
    return(random.randint(1, 5000))

def getClientCredentials():
    name = input("nimi: ")
    money = input("raha: ")