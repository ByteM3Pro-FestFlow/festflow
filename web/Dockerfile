# Se construiește din rădăcina repo-ului: docker build -f web/Dockerfile .
# Build-ul are nevoie de internet, pentru pachetele npm și fonturile Google; la rulare, nu.
FROM node:24-alpine AS build
WORKDIR /app/web
ENV NEXT_TELEMETRY_DISABLED=1
COPY web/package.json web/package-lock.json ./
COPY web/scripts ./scripts
RUN npm ci --no-audit --no-fund
COPY map /app/map
COPY design/generated/tokens.css /app/design/generated/tokens.css
COPY design/tokens.json /app/design/tokens.json
COPY web ./
# Adresa simulatorului intră în rutele panoului la build (/simulare, vezi next.config.ts).
ARG SIM_URL=ws://simulator:8765/ws
ENV SIM_URL=$SIM_URL
RUN npm run build

FROM node:24-alpine
WORKDIR /app/web
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build --chown=node:node /app/web/.next/standalone /app
COPY --from=build --chown=node:node /app/web/.next/static ./.next/static
COPY --from=build --chown=node:node /app/web/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
