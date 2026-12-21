# Build context: the repository root (the API needs packages/shared).
FROM node:22-alpine AS base
WORKDIR /app
COPY package.json package-lock.json ./
COPY packages/shared/package.json packages/shared/
COPY apps/sevline-api/package.json apps/sevline-api/
COPY apps/sevline-web/package.json apps/sevline-web/
# The in-memory MongoDB is only for tests; don't download it into the image.
ENV MONGOMS_DISABLE_POSTINSTALL=1

FROM base AS dev
RUN npm ci --workspace apps/sevline-api --workspace packages/shared
COPY packages/shared packages/shared
COPY apps/sevline-api apps/sevline-api
WORKDIR /app/apps/sevline-api
CMD ["node", "--watch", "src/index.js"]

FROM base AS prod
RUN npm ci --omit=dev --workspace apps/sevline-api --workspace packages/shared
COPY packages/shared packages/shared
COPY apps/sevline-api apps/sevline-api
WORKDIR /app/apps/sevline-api
USER node
CMD ["node", "src/index.js"]
