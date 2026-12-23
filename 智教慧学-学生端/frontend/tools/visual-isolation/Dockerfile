FROM mcr.microsoft.com/playwright:v1.65.2-noble
WORKDIR /check
RUN npm install --ignore-scripts --no-audit --no-fund playwright@1.65.2
COPY tools/visual-check.mjs tools/visual-check-layout.mjs tools/visual-action-diagnostics.mjs tools/
COPY src/features/visual-apps/runtime.ts src/features/visual-apps/
# 使用镜像自带的 Chromium，继续要求浏览器沙箱。
RUN sed -i "s/channel: 'chrome', //" tools/visual-check.mjs && grep -q 'chromiumSandbox: true' tools/visual-check.mjs
USER pwuser
ENV HOME=/tmp
ENTRYPOINT ["timeout","-k","2","82","node","--experimental-strip-types","tools/visual-check.mjs"]
