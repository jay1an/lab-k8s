# 构建上下文为仓库根目录，例如：
#   docker build -f deploy/lab-portal-candidate/Dockerfile -t lab-portal-candidate:<git-sha> .
# 本环境没有构建/推送镜像，image digest 由发布流水线生成，不能伪造。
FROM node:22.20.0-bookworm-slim AS build
WORKDIR /src
COPY web/lab-portal/package.json web/lab-portal/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/lab-portal/ ./
ARG VITE_CODER_ACCESS_URL
ARG VITE_CODER_APP_HOSTNAME
ENV VITE_CODER_ACCESS_URL=$VITE_CODER_ACCESS_URL \
    VITE_CODER_APP_HOSTNAME=$VITE_CODER_APP_HOSTNAME \
    VITE_PORTAL_ENV=production \
    VITE_ALLOW_FIXTURE=false
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
# 发布流水线应固定 digest；这里只固定可追溯 tag，未声称已构建。
COPY deploy/lab-portal-candidate/nginx.conf /etc/nginx/nginx.conf
COPY --from=build /src/dist/ /usr/share/nginx/html/
USER 101
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD wget -q -O- http://127.0.0.1:8080/healthz || exit 1
