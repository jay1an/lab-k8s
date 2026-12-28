# 构建上下文为仓库根目录，例如：
#   docker build -f deploy/lab-portal-candidate/Dockerfile -t lab-portal-candidate:<git-sha> .
# 本环境没有构建/推送镜像，image digest 由发布流水线生成，不能伪造。
FROM node:22.20.0-bookworm-slim AS build
WORKDIR /src/web/lab-portal
COPY web/lab-portal/package.json web/lab-portal/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/lab-portal/ ./
COPY deploy/lab-portal-candidate/Dockerfile deploy/lab-portal-candidate/nginx.conf /src/deploy/lab-portal-candidate/
COPY contracts/ /src/contracts/
COPY services/lab-runtime/internal/training/examples/train.py services/lab-runtime/internal/training/examples/train_ddp.py /src/services/lab-runtime/internal/training/examples/
COPY services/lab-policy/internal/model/student_access.json services/lab-policy/internal/model/workspace_templates.json /src/services/lab-policy/internal/model/
COPY services/lab-policy/internal/model/testdata/student_access_cases.json services/lab-policy/internal/model/testdata/workspace_sizes.json /src/services/lab-policy/internal/model/testdata/
ARG VITE_CODER_ACCESS_URL
ARG VITE_CODER_APP_HOSTNAME
ARG PORTAL_SOURCE_REF
ARG VITE_IDP_STATIC_CONFIG=
ARG VITE_IDP_RUNTIME_CONFIG=
ARG VITE_IDP_ISSUER=
ARG VITE_IDP_CLIENT_ID=
ARG VITE_IDP_END_SESSION_ENDPOINT=
ARG VITE_IDP_POST_LOGOUT_REDIRECT=
ARG VITE_IDP_TRUSTED_ISSUER=
RUN test -n "$VITE_CODER_ACCESS_URL" && test -n "$VITE_CODER_APP_HOSTNAME" && test -n "$PORTAL_SOURCE_REF"
ENV VITE_CODER_ACCESS_URL=$VITE_CODER_ACCESS_URL \
    VITE_CODER_APP_HOSTNAME=$VITE_CODER_APP_HOSTNAME \
    VITE_PORTAL_ENV=production \
    VITE_ALLOW_FIXTURE=false \
    VITE_IDP_STATIC_CONFIG=$VITE_IDP_STATIC_CONFIG \
    VITE_IDP_RUNTIME_CONFIG=$VITE_IDP_RUNTIME_CONFIG \
    VITE_IDP_ISSUER=$VITE_IDP_ISSUER \
    VITE_IDP_CLIENT_ID=$VITE_IDP_CLIENT_ID \
    VITE_IDP_END_SESSION_ENDPOINT=$VITE_IDP_END_SESSION_ENDPOINT \
    VITE_IDP_POST_LOGOUT_REDIRECT=$VITE_IDP_POST_LOGOUT_REDIRECT \
    VITE_IDP_TRUSTED_ISSUER=$VITE_IDP_TRUSTED_ISSUER \
    PORTAL_SOURCE_REF=$PORTAL_SOURCE_REF
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine
# 发布流水线应固定 digest；这里只固定可追溯 tag，未声称已构建。
COPY deploy/lab-portal-candidate/nginx.conf /etc/nginx/nginx.conf
# dist 内容就是 HTML 根；nginx 以 -p /usr/share/nginx/ 解析相对 root html。
COPY --from=build /src/web/lab-portal/dist/ /usr/share/nginx/html/
USER 101
EXPOSE 8080
CMD ["nginx", "-p", "/usr/share/nginx/", "-g", "daemon off;"]
HEALTHCHECK --interval=30s --timeout=3s --retries=3 CMD wget -q -O- http://127.0.0.1:8080/healthz || exit 1
