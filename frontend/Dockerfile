FROM node:20-alpine

WORKDIR /app

# Install dependencies
COPY package*.json ./
RUN npm ci

# Copy source code
COPY . .

# Build production application
RUN npm run build

# Expose port
EXPOSE 3000

# Run production server
CMD ["npm", "run", "start"]
