FROM node:24-slim AS ui
WORKDIR /web
COPY web/ .
RUN --mount=type=secret,id=ca \
    if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    npm ci --no-fund --no-audit && npm run build && rm -rf node_modules /root/.npm

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=ca \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; \
    pip install --no-cache-dir -r requirements.txt && mkdir data && chown 10001 data
COPY --chmod=755 gateway gateway
COPY --chmod=755 --from=ui /web/dist web/dist
USER 10001
EXPOSE 3000
CMD ["uvicorn","gateway.main:app","--host","0.0.0.0","--port","3000","--no-access-log"]
