FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends curl libegl1 libgles2 libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY download_models.sh .
RUN ./download_models.sh /srv/models
COPY app ./app
ENV UME_MODELS_DIR=/srv/models UME_DATA_DIR=/data
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
