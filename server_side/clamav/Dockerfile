# syntax=docker/dockerfile:1

# The malware scanner: ClamAV as its own small service (ARCHITECTURE §12.2,
# MEMORY D-214). It reads hostile files, so it is not part of the image of the
# API and the worker, which holds our secrets.
# Build it in `server_side/clamav/`:  docker build -t behoerdenbrief-clamav .

# `_base`: the official image without virus signatures. They come from
# freshclam at the first start and stay in a volume.
# The tag is built again for updates of its Linux packages, so only the digest
# names one exact image. Dependabot updates the digest. A new ClamAV version is
# changed here by hand, because Dependabot cannot read a tag with "_base".
FROM clamav/clamav:1.5.5_base@sha256:ee425afd8686954aa1cb6588d92d38ede7b26323e8a1c16b4a9fa1d05032463a

COPY --chmod=0644 clamd.conf freshclam.conf /etc/clamav/
COPY --chmod=0755 start-clamd.sh check-clamd.sh /usr/local/bin/

# The user of the image, never root.
USER clamav

# Without the start script of the image: it starts clamd and freshclam
# together, and it stays alive when one of them dies. Then Docker would never
# start the container again. docker-compose.yml runs this image twice: once
# with this command, and once with freshclam.
ENTRYPOINT []
CMD ["start-clamd.sh"]
