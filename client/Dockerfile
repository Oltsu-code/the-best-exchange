FROM python:3.14-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY client.py index.html ./

EXPOSE 3000

CMD ["python", "client.py"]
