FROM node:22-bookworm-slim
WORKDIR /app
RUN printf '%s\n' \
  'import http from "node:http";' \
  'http.createServer((req, res) => {' \
  '  if (req.url === "/api/health") { res.writeHead(200); res.end("ok"); return; }' \
  '  res.writeHead(404); res.end();' \
  '}).listen(8080, "0.0.0.0");' \
  > server.mjs
USER node
EXPOSE 8080
CMD ["node", "server.mjs"]