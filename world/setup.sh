#!/bin/bash
# One-time generation of the world's private CA, TLS key and the owner's SSH key.
set -euo pipefail
cd "$(dirname "$0")/generated"
if [ ! -f ca.crt ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 1095 -keyout ca.key -out ca.crt \
    -subj "/C=TW/O=National Institute of Disease Research/CN=NIDR Corporate Root CA" 2>/dev/null
  openssl genrsa -out server.key 2048 2>/dev/null
fi
[ -f id_ed25519 ] || ssh-keygen -q -t ed25519 -N "" -C "chienyu@chienyu-ws" -f id_ed25519
ls -1
