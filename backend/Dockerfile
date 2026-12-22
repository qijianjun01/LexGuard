FROM public.ecr.aws/docker/library/python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY lexguard lexguard
COPY tools/bind_legacy.py tools/bind_legacy.py
USER 10001:10001
CMD ["uvicorn", "lexguard.api:app", "--host", "0.0.0.0", "--port", "8443", "--ssl-certfile", "/tls/cert.pem", "--ssl-keyfile", "/tls/key.pem", "--no-access-log", "--no-proxy-headers"]
