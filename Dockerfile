FROM python:3.12-slim
ENV DBT_SEND_ANONYMOUS_USAGE_STATS=false PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt Dockerfile ./
RUN pip install --no-cache-dir -r requirements.txt
COPY contracts/ contracts/
COPY data/ data/
ARG REVISION=local
ENV REVISION=$REVISION
ENTRYPOINT ["python","-m","data.pipeline"]
