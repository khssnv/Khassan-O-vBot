FROM python:3.15.2-slim-trixie AS production
LABEL maintainer="Alisher A. Khassanov <a.khssnv@gmail.com>" \
      description="Khassan-O-vBot" \
      org.opencontainers.image.source="https://github.com/khssnv/Khassan-O-vBot"

ARG APP_PATH=/github.com/khssnv/Khassan-O-vBot/

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH="${APP_PATH}"

WORKDIR $APP_PATH
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY . $APP_PATH

CMD ["python", "-m", "khassan_o_vbot"]
