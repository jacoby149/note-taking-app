# Multi-stage build: compile the TypeScript app with bun, serve it with nginx.
# nginx also proxies /api/ to the FastAPI service, so the browser talks to a
# single origin (no CORS).

FROM oven/bun:alpine AS build
WORKDIR /app
COPY package.json bun.lock* ./
RUN bun install --frozen-lockfile
COPY . .
RUN bun run build

FROM nginx:alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=5 \
    CMD wget -qO- http://127.0.0.1/ | grep -qi "port of spain" || exit 1
