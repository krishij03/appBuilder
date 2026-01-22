 FROM node:18-alpine
 WORKDIR /app
 COPY package.json /app/package.json
 COPY . /app
 RUN npm i && npm run build
 EXPOSE 5173
 CMD ["npm", "run", "preview"]

