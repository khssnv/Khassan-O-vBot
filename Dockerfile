FROM python:3.15.2-slim-trixie AS production
LABEL maintainer="Alisher A. Khassanov <a.khssnv@gmail.com>" \
      description="Khassan-O-vBot" \
      org.opencontainers.image.source="https://github.com/khssnv/Khassan-O-vBot"

ARG APP_PATH=/github.com/khssnv/Khassan-O-vBot/

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH="${APP_PATH}"
ENV POETRY_VERSION=2.5.2

RUN pip install "poetry==$POETRY_VERSION"

WORKDIR $APP_PATH
COPY poetry.lock pyproject.toml $APP_PATH
RUN poetry config virtualenvs.create false \
  && poetry install --only main --no-root --no-interaction --no-ansi

COPY . $APP_PATH

CMD ["python", "-m", "khassan_o_vbot"]
