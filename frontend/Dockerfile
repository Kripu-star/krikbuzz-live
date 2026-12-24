# Step 1: turn the React code into plain files
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# Step 2: Caddy serves those files itself, so the API copies only do live work
FROM caddy:2-alpine
COPY --from=build /app/dist /srv/www
