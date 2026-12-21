FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt services.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt -r services.txt && useradd -m investigator && mkdir /data && chown investigator /data
COPY *.py *.json ./
COPY web web
ENV ROOTSENSE_DB=/data/incidents.db
USER investigator
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8011"]
