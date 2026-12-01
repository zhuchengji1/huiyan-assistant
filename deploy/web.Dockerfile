FROM node:22-bookworm-slim AS build
ENV NEXT_TELEMETRY_DISABLED=1 HUIYAN_API_ORIGIN=http://api:8791
WORKDIR /app
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM node:22-bookworm-slim
ENV NEXT_TELEMETRY_DISABLED=1 NODE_ENV=production HUIYAN_API_ORIGIN=http://api:8791
WORKDIR /app
COPY --from=build --chown=node:node /app /app
USER node
EXPOSE 8790
CMD ["node", "node_modules/next/dist/bin/next", "start", "-H", "0.0.0.0", "-p", "8790"]
