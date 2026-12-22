# LexGuard production deployment

This profile is separate from the Windows loopback development compose.yaml.
Deploy only to a supported Linux Docker host with a registered DNS domain.

1. Point the domain's DNS A/AAAA records at the host. Allow inbound TCP 80 and 443 and UDP 443 at the firewall.
2. Copy .env.example to .env. Replace every example value. Generate a PostgreSQL password from base64url characters, a Fernet key with python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())", and SMTP credentials from your mail provider. Store the Fernet key in a separately encrypted offline backup. Protect .env with mode 0600. Never commit or include it in support logs.
3. Use a sender address authorized by the SMTP provider. The API uses authenticated implicit TLS SMTP on port 465. On first registration the SMTP server sends a six digit code to the user.
4. From the deploy directory run `docker compose --env-file .env -f compose.production.yaml config -q` to validate settings without printing credentials. Then run `docker compose --env-file .env -f compose.production.yaml up --build -d`.
5. Verify https://<LEXGUARD_DOMAIN>/health with a trusted client. Check docker compose --env-file .env -f compose.production.yaml ps. Test registration and password recovery only with authorized addresses.
6. Update the host with docker compose pull and docker compose --env-file .env -f compose.production.yaml up --build -d. Caddy's public certificate and account data persist in named volumes.

The database listens only inside the Docker data network. The API also joins the isolated edge network to receive HTTPS requests from Caddy. Uvicorn trusts proxy headers exclusively from Caddy's static container address 172.30.0.2. Do not attach untrusted workloads to that network or change the proxy address without updating the Uvicorn allowlist. HTTPS terminates at Caddy. API-to-PostgreSQL stays on the private data network.

For a production Android release, create mobile/android/key.properties locally from a separately managed Android upload/release keystore. Do not commit either file. A missing or incomplete production signing configuration fails the Android release build instead of falling back to the shared debug signer. Keep the same release key for application updates. Build with flutter build appbundle --release --dart-define=LEXGUARD_API_URL=https://<LEXGUARD_DOMAIN>. The desktop controls that define at build time whether the production server address is embedded in the client. Debug builds retain the local development address.

The cloud host, DNS, mail credentials, production signing key, firewall and actual deployment are intentionally operator-supplied. No cloud resources or accounts are provisioned by this repository profile.

## Existing data

Production disables legacy bearer tokens and simulated verification codes. Before the user registers, an administrator can associate an existing task owner with a verified email address. Check ownership first, then run `docker compose --env-file .env -f compose.production.yaml exec api python -m tools.bind_legacy --owner OLD_OWNER --email owner@example.org` using the correct values. Registration still requires the code sent by SMTP. A matching nickname alone grants no rights.

Run `bash backup.sh` from this directory for an encrypted PostgreSQL dump. Store the archive, backup password, and original application encryption key securely. Retain and expire backup copies separately from the live database. Test restores only in an isolated deployment. `bash restore.sh backups/FILE.dump.enc` replaces existing database objects in the target deployment. Stop API writes, verify the source and destination, and make a current backup before restoring.
