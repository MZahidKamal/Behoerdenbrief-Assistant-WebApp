#!/bin/sh
# The health check of clamd (MEMORY D-214).
#
# When clamd cannot load new signatures, it keeps running without any. It then
# answers every scan with an error, also after the files are good again, and
# only a new start helps. The health check of the image sends only PING, so it
# would not notice this.
set -eu

# The port that the worker uses too. clamd ends each reply with a zero byte.
version="$(printf 'zVERSION\0' | nc -w 20 127.0.0.1 3310 | tr -d '\0')"

case "$version" in
  */4294967295/*)
    # This number means: no signatures are loaded. The container ends together
    # with clamd, and Docker starts it again.
    echo "clamd lost its signatures. It is stopped, so that it starts again."
    kill "$(pidof clamd)"
    exit 1
    ;;
  "ClamAV "*/*/*)
    echo "$version"
    ;;
  *)
    echo "clamd does not answer with the date of its signatures."
    exit 1
    ;;
esac
