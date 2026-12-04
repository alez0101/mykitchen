FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY static static
COPY samples samples
RUN useradd -u 1000 kitchen && mkdir /data && chown kitchen /data
USER kitchen
ENV KITCHEN_DATA=/data KITCHEN_HOST=0.0.0.0 KITCHEN_HOME_HOST=0.0.0.0 PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8799
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s CMD python -c "import os,urllib.request as u; from urllib.parse import urlparse as p; u.urlopen(u.Request('http://127.0.0.1:'+os.environ.get('KITCHEN_PORT','8799')+'/healthz', headers={'Host': p(os.environ.get('KITCHEN_URL','http://localhost:8799')).netloc}), timeout=4)"
CMD ["python", "app/server.py"]
