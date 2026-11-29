# SPEEDY LIVE cross-network calling qualification

This checklist is a manual release gate. GitHub CI can validate the Worker, database migrations, WebSocket ticket security and frontend build, but it cannot prove real-world browser media connectivity across independent NATs.

## Preconditions

- Deploy the API signaling branch to the intended staging Worker only after review and confirmation of the Cloudflare target.
- Apply D1 migrations before Worker deployment.
- Provision coturn using `infra/turn/coturn/README.md`; configure matching `STUN_URLS`, `TURN_URLS` and secret `TURN_SHARED_SECRET`.
- Keep the customer website preview mode disabled only in a protected staging build with authenticated test accounts. Do not enable public customer calls before the tests below pass.
- Use two separate verified customer accounts and two devices/browsers.
- Confirm both devices grant camera and microphone permission over HTTPS.
- Confirm no recording is running; recording remains unavailable.

## Test matrix

| Test | Device A | Device B | Expected result |
| --- | --- | --- | --- |
| Same Wi-Fi | Desktop Chrome | Android Chrome | Two-way audio/video |
| Wi-Fi to mobile data | Desktop Wi-Fi | Android cellular | Two-way audio/video, normally via TURN if NAT requires it |
| Mobile to mobile | Android cellular network 1 | Android cellular network 2 | Two-way audio/video |
| Strict network | Corporate/restricted Wi-Fi | Mobile data | TURN/TLS path succeeds when TCP/TLS relay is configured |
| Permission denied | Camera or microphone denied | Normal device | Clear error; no stuck active call |
| Peer declines | Any | Any | Invitation ends without room |
| Peer joins late | Any | Any | Queued initial SDP offer is delivered |
| Participant hangs up | Any | Any | Other side closes and room history records ended state |
| Room expires | Any | Any | Tickets and signaling reject expired room |

## Evidence to record

For each successful pair, record:

- UTC timestamp, browser and OS versions.
- Whether the pair used Wi-Fi, cellular or restricted network.
- WebRTC `iceConnectionState` and `connectionState`.
- Selected candidate pair type (`host`, `srflx`, or `relay`) from `RTCPeerConnection.getStats()`.
- Whether audio and video both worked in both directions.
- Approximate connection setup time and whether the call remained stable for 10 minutes.
- Whether the call ended cleanly and appeared in both customers' call history.

A TURN test is not proven merely because a TURN URL exists. At least one successful test must show a selected `relay` candidate pair and media in both directions.

## Release criteria

- All expected tests pass on at least two current mobile/desktop browser combinations.
- At least one successful Wi-Fi-to-cellular and one restricted-network test use a relay candidate.
- No cross-account invitation, room-ticket, history or recording-consent access is possible.
- Repeated calls, participant reconnects, call expiry and hang-up do not leak room messages or leave stale rooms.
- TURN bandwidth, allocation limits and abuse alerts are configured.
- Any failed test is fixed and re-run before enabling calls for customers.

## Current status

Not yet run against a provisioned public TURN server or two external customer devices. The signaling integration tests and customer build passing in GitHub Actions are necessary but not sufficient for this release gate.
