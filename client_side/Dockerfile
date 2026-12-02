# syntax=docker/dockerfile:1

# Development image for the web app (ARCHITECTURE §12.2).
# Only for local development with Docker Compose; Netlify builds the
# frontend itself. The code is not copied: Compose mounts client_side/ into
# /app, so saved changes appear at once.
# Settings come from client_side/.env.local when the container starts; the
# image itself never contains secrets or a `.env` file.

# Node.js 26, the current LTS: the same major version as on the developer's
# computer and later in CI (MEMORY D-107). An exact tag, never "latest".
FROM node:26.14.0-trixie-slim

# Next.js sends no usage data.
ENV NEXT_TELEMETRY_DISABLED=1

# The image already has the user "node" (uid 1000) without root rights.
# /app belongs to this user, so npm and Next.js can write there. The app
# runs as this user, never as root.
WORKDIR /app
RUN chown node:node /app
USER node

# Install the packages exactly as in package-lock.json (`npm ci`), including
# the dev packages that `next dev` needs. This layer is rebuilt only when the
# two package files change. npm's download cache lives outside the image.
COPY --chown=node:node package.json package-lock.json ./
RUN --mount=type=cache,target=/home/node/.npm,uid=1000,gid=1000 \
    npm ci

# An empty .next folder that belongs to "node". Compose puts an anonymous
# volume here, and Docker gives the new volume this folder's owner. Without
# it, the volume would belong to root and Next.js could not write there.
RUN mkdir .next

EXPOSE 3000

LABEL org.opencontainers.image.source="https://github.com/MZahidKamal/Behoerdenbrief-Assistant-WebApp" \
      org.opencontainers.image.description="Behördenbrief Assistant frontend (local development only)"

# The development server with Fast Refresh. `next dev` listens on 0.0.0.0 by
# default (Next.js CLI docs), so the published port reaches it.
CMD ["npm", "run", "dev"]
