# Development image for the Chessway web app (optional; native dev doesn't need it).
FROM node:24-alpine

WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1

# pnpm version must match "packageManager" in package.json. Installed via npm,
# so it doesn't depend on corepack (removed from Node.js 25+).
RUN npm install -g pnpm@12.26.0

COPY package.json pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile

COPY . .

EXPOSE 3000
CMD ["pnpm", "dev", "--hostname", "0.0.0.0"]
