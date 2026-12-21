FROM node:24-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production PORT=3000
# The build holds everything: no package is installed here.
COPY --from=build /app/build build
COPY package.json server.js ./
# Files from a NAS share can arrive without read permission.
RUN chmod -R u=rwX,go=rX /app
USER node
EXPOSE 3000
CMD ["node", "server.js"]
