FROM python:3.13-slim

WORKDIR /app

# Copy everything and install
COPY . .
RUN pip install --no-cache-dir pyarrow && \
    pip install --no-cache-dir -e .

# Persist trading data outside the container
VOLUME ["/app/data_files"]

ENV CTE_EXCHANGE_SANDBOX=true \
    TZ=Asia/Shanghai

CMD ["python", "-u", "main.py", "trade", "--sandbox", "--no-tui"]
