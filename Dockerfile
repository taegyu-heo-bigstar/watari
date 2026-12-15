FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml .
COPY watari_common watari_common
COPY core core
COPY light light
COPY ryuzaki ryuzaki
COPY runtime_controller runtime_controller
RUN pip install --no-cache-dir .
ENV PYTHONUNBUFFERED=1
CMD ["uvicorn","core.main:app","--host","0.0.0.0","--port","8000","--workers","1"]
