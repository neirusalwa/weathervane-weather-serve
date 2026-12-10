#!/bin/sh
# Generate a local CA + a server cert for the MSN weather API hosts.
# The CA cert (certs/ca.crt) must be installed into the Windows clients'
# "Local Machine\Trusted Root Certification Authorities" store.
set -e
mkdir -p certs && cd certs

if [ ! -f ca.key ]; then
  openssl req -x509 -newkey rsa:2048 -keyout ca.key -out ca.crt -days 3650 -nodes \
    -subj "/CN=Weathervane Local CA"
fi

openssl req -newkey rsa:2048 -keyout server.key -out server.csr -nodes \
  -subj "/CN=api.msn.com"

cat > san.cnf <<'EOF'
subjectAltName=DNS:api.msn.com,DNS:www.api.msn.com,DNS:ppe-api.msn.com
EOF

openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial \
  -out server.crt -days 825 -extfile san.cnf

echo "Done. Distribute certs/ca.crt to clients; mount this certs/ dir into the container."
