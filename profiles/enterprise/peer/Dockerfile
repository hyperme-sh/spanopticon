FROM node:24.15.0-alpine3.23
WORKDIR /peer
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && mkdir /data && chown node:node /data
COPY worker.mjs admission.mjs feed.mjs peer.mjs server.mjs ./
USER node
EXPOSE 8080
CMD ["node", "server.mjs"]
