# Painel Next.js. Build com bun, execução com o servidor do próprio Next.
FROM oven/bun:1.3 AS deps
WORKDIR /app
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile

FROM oven/bun:1.3 AS build
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
# A URL da API é lida em tempo de execução pelo rewrite do servidor, não entra
# no bundle do cliente — por isso o build não precisa saber o endereço final.
RUN bun run build

FROM oven/bun:1.3 AS run
WORKDIR /app
ENV NODE_ENV=production
COPY --from=build /app/.next ./.next
COPY --from=build /app/node_modules ./node_modules
COPY --from=build /app/package.json ./package.json
COPY --from=build /app/next.config.ts ./next.config.ts
EXPOSE 3000
CMD ["bunx", "next", "start", "--port", "3000", "--hostname", "0.0.0.0"]
