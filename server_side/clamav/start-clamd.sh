#!/bin/sh
# Start clamd when all signature files are there (MEMORY D-214).
#
# At the first start, freshclam adds the three files one after another. clamd
# also starts with only one of them. Then it would call a file clean that it
# checked with a small part of the signatures.
set -eu

signature_directory=/var/lib/clamav

# freshclam names a file .cvd (whole download) or .cld (after an update).
has_signature_file() {
  [ -f "$signature_directory/$1.cvd" ] || [ -f "$signature_directory/$1.cld" ]
}

until has_signature_file main && has_signature_file daily &&
  has_signature_file bytecode; do
  echo "Waiting for the signature files main, daily and bytecode."
  sleep 5
done

# `exec`: clamd takes the place of this script, so the container ends with it.
exec clamd --foreground
