# SPEEDY LIVE self-hosted TURN relay (coturn)

This is a deployment template only. It does not provision a server, DNS name, public IP, TLS certificate, or firewall rules.

## Host requirements

- A Linux server with a public IPv4 address and Docker Compose.
- A DNS name such as `turn.your-domain.example` pointed to that server.
- UDP and TCP 3478 open, and UDP relay ports 49160–49200 open in the host firewall and provider firewall. Open TCP 5349 only after configuring a valid TLS certificate and enabling the Coturn TLS listener.
- Enough network bandwidth for concurrent video calls. Set limits and monitor egress before production use.
- The supplied compose file deliberately disables TLS until a valid certificate is installed. For production `turns:` use, mount the certificate and private key, add Coturn `--cert`, `--pkey` and `--tls-listening-port=5349` options, remove `--no-tls`, and open TCP 5349. Do not use self-signed certificates for customer browsers.

## Setup

1. Provision the server yourself; no server or paid service is created by this repository.
2. Copy `.env.example` to `.env` on the host. Generate a unique random `TURN_SHARED_SECRET` of at least 32 bytes. Never commit the real secret.
3. Set `TURN_REALM`, `TURN_RELAY_IP` (the server's interface/private IP), and `TURN_EXTERNAL_IP` (the public IP). If the server is behind NAT, use Coturn's `public-ip/private-ip` form for `TURN_EXTERNAL_IP`.
4. Review the quotas, bandwidth caps and port ranges against the server capacity.
5. Start with `docker compose up -d` and verify coturn logs and external UDP/TCP reachability.
6. Configure the SPEEDY LIVE API Worker:
   - `STUN_URLS=stun:turn.your-domain.example:3478`
   - `TURN_URLS=turn:turn.your-domain.example:3478?transport=udp,turn:turn.your-domain.example:3478?transport=tcp`
   - Store the exact same `TURN_SHARED_SECRET` as a Worker secret, never as a public variable.
   - Set `TURN_CREDENTIAL_TTL_SECONDS=600` (or another value from 60 to 3600).
7. Test two real devices on different networks (for example mobile data and Wi-Fi). Confirm ICE selects a relay candidate and media flows in both directions.
8. For TLS TURN, add the certificate and key mounts/options, open TCP 5349, and set a `turns:` URL only after certificate validation succeeds.

## Security

- The API generates time-limited TURN REST credentials per authenticated account. The shared HMAC secret stays in the Worker and on the TURN host.
- Rotate the shared secret in a coordinated maintenance window; old issued credentials stop working.
- Keep the TURN administration CLI disabled and do not expose management ports.
- Monitor allocation count, bandwidth, abuse, and unexpected egress. Apply account-level call rate limits before opening customer access.
- TURN relays media; they do not record calls or apply AI effects.

## Current status

Not provisioned or tested against a real public server. The API can issue short-lived credentials once the matching Worker secret and URLs are configured. The public customer UI remains in preview mode and call feature flag defaults off.
