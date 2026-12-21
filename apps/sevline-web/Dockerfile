# Build context: the repository root (the web app needs packages/shared).
FROM node:22-alpine AS dev
WORKDIR /app
COPY package.json package-lock.json ./
COPY packages/shared/package.json packages/shared/
COPY apps/sevline-api/package.json apps/sevline-api/
COPY apps/sevline-web/package.json apps/sevline-web/
RUN npm ci --workspace apps/sevline-web --workspace packages/shared
COPY packages/shared packages/shared
COPY apps/sevline-web apps/sevline-web
WORKDIR /app/apps/sevline-web
CMD ["npx", "vite", "--host", "0.0.0.0", "--port", "5173", "--strictPort"]

FROM dev AS build
RUN npm run build

FROM caddy:2-alpine AS prod
COPY apps/sevline-web/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/apps/sevline-web/dist /srv
