# Personal Knowledge AI — imagen del frontend (React + Vite servido por nginx)
#
# El contexto de build es la RAÍZ del repositorio, porque el package-lock.json
# de los workspaces npm vive allí:
#   docker build -t pkai-web -f apps/web/Dockerfile .
#
# VITE_API_URL=/api/v1 hace que el navegador llame a su propio origen y nginx
# haga de proxy inverso hacia el contenedor api (sin CORS, con soporte SSE).
FROM node:22-alpine AS build

ENV VITE_API_URL=/api/v1

WORKDIR /build
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/
RUN npm ci --no-audit --no-fund

COPY apps/web ./apps/web
RUN npm run build --workspace apps/web

FROM nginx:1.27-alpine

COPY apps/web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /build/apps/web/dist /usr/share/nginx/html

EXPOSE 80
