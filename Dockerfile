FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

ENV DATA_DIR=/app/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN groupadd --gid 10051 senezh \
    && useradd --uid 10051 --gid 10051 --no-create-home --shell /usr/sbin/nologin senezh \
    && install -d -o senezh -g senezh -m 0700 /app/data
COPY --chown=senezh:senezh bot.py config.py database.py webpanel.py ./
COPY --chown=senezh:senezh cogs/*.py ./cogs/
COPY --chown=senezh:senezh webpanel/index.html ./webpanel/
COPY --chown=senezh:senezh deploy/healthcheck.py ./deploy/
USER senezh

EXPOSE 17890

CMD ["python", "bot.py"]
