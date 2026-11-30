# Repeat-safe export upload (R20) and per-device keys (R7), branch `p7a-upload-id-device-tokens`

Work package P7a of the darktable app (its brief: `docs/briefs/P7a-lpl-upload-id-device-tokens.md` in the app repo).
Builds on `docs/exports-r18.md`.

## What was done
| Item | State |
|---|---|
| Part A: `upload_id` on `POST /api/photos/{id}/exports`; column `photo_exports.upload_id`, unique per (agent, upload_id); `db.migrate` adds it | done (`server/lpl/exports.py`, `api.py`) |
| Repeat with the same pair, same photo, same size: `200` same `export_id` and `path`, `"repeat": true`, nothing stored (body drained) | done |
| Same pair, other size or other photo: `409 {"error": "upload_id_conflict"}` | done |
| Pair stored but its file gone: stored again as new | done |
| Parallel POSTs with one pair: one file (per-pair lock + check under the write lock + unique index) | done, tested with 3 threads |
| Cap `upload_id` | done |
| Part B: `POST /api/agents/pair`, table `device_tokens` (SHA-256 only), pairing again revokes the agent's older keys | done (`server/lpl/tokens.py`) |
| Auth middleware accepts a non-revoked device key; `last_used` at most once a minute; key with another agent: 403 | done |
| `GET /api/auth/token` answers `kind` | done |
| `GET /api/agents/tokens`, `DELETE /api/agents/tokens/{id}`: password or web login only | done |
| No `LPL_PASSWORD`: nothing changes, pair answers `400 {"error": "no_password"}` | done |
| Cap `device_tokens` | done (always listed; with no password the server simply needs no key) |
| Web: Devices page "Access: own key since <date>, last used <time>" / "Access: shared password" / "Access: key revoked", "Revoke key" with confirmation, desktop and phone | done (`web/src/devices.ts` `accessLine`, `components/Devices.tsx`) |
| PC agent: pairs, saves the key, deletes the password from its config; 401 with a key: terminal asks for the password and pairs again, service stops with a message | done (`agent/lpl_agent.py` `pair_if_due`, `key_refused`) |

## Request / response shapes
**Upload (R20)**
```
POST /api/photos/{id}/exports?agent=<id>&version=<n>&name=<file>[&size=<bytes>][&upload_id=<1..64 of A-Za-z0-9_->]
200 {"export_id": 12, "path": "exports/..."}                       first time
200 {"export_id": 12, "path": "exports/...", "repeat": true}       same agent + upload_id, same photo, same size
409 {"error": "upload_id_conflict"}                                 same pair, other size (size= or bytes received) or other photo
400 bad upload_id
```
- The pair is (agent, upload_id): the same `upload_id` from another agent is another upload.
- An export deleted in the web UI loses its row, so the pair is free again; a file removed by hand keeps its row, whose
  `upload_id` is cleared when the pair comes again (then stored as new).
- Without `upload_id`: as before (a taken name becomes `name (2).ext`).

**Per-device keys (R7)**
```
POST   /api/agents/pair   {"agent": <install id>, "name": <device name>}   header x-lpl-token: <password> (or web login)
       -> 200 {"token": "<43 chars, url-safe>", "token_id": 7}   shown once; only its SHA-256 is stored
       -> 400 {"error": "no_password"} (server without LPL_PASSWORD); 400 no agent; 403 when called with a device key
GET    /api/auth/token    -> {"required": true, "ok": true, "kind": "password"}
                          -> {"required": true, "ok": true, "kind": "device", "token_id": 7, "agent": "<id>"}
GET    /api/agents/tokens        -> {"tokens": [{"id","agent","name","created","last_used","revoked","refused"}]}
DELETE /api/agents/tokens/{id}   -> {"ok": true}            (both: password or web login; a device key gets 403)
GET    /api/agents           each agent carries "access": {"kind": "password"} | {"kind": "device", "token_id", "since",
                             "last_used"} | {"kind": "revoked", "token_id", "revoked", "refused"}
```
- A device key sent with a query `agent=` or a heartbeat `id` naming another agent: `403`.
- A revoked key answers `401` as any wrong key; the server notes when it was still tried (`refused`, at most once a
  minute), so the Devices page can say "<device> tried it just now; it needs the password again".
- The shared password and the web login keep working for every caller. Pairing again for one agent revokes its older keys.
- Keys are never logged; the log names the token id.

## PC agent
- After a heartbeat whose `server_caps` has `device_tokens`, an agent with a password and no key pairs, stores
  `token` and `token_id` in its config file and removes `password` from it. The local library it starts sends the key
  to the NAS (`LPL_NAS_PASSWORD`). An older server: nothing changes.
- 401 to its key: logged with the token id; the key is removed from the config. In a terminal it asks for the password
  (`getpass`), then pairs again. As a service (no terminal: the Windows exe, the Linux service) it stops; the log says
  "This PC's key was revoked ... run its setup again (lpl_agent --setup) and give the password". A heartbeat cannot be
  sent with a revoked key, so the Devices page shows it through the server's `refused` note instead.
- `--setup` with a new password drops an old key; `--status` prints neither password nor key.
- Windows exe and Linux install script: unchanged.

## Tests
- Server: `cd server && python -m pytest -q`: 342 passed, 2 skipped (319 before this branch, 328 after part A).
  New: `tests/test_upload_id.py` (9: repeat, repeat without size, conflict by size / bytes / photo, other agent,
  deleted then again and removed-by-hand then again, no id unchanged, bad ids, 3 parallel POSTs, unique index, cap),
  `tests/test_device_tokens.py` (10: pair and use, only the hash stored and the key not logged, last_used once a
  minute, revoke, pair again revokes older, wrong agent 403 (heartbeat and query), no password, shared password still
  works, list/revoke/pair refuse a device key and need the password or the login, Devices page access),
  `tests/test_pc_agent_tokens.py` (4: pairs and forgets the password, older server, revoked key stops a service,
  revoked key in a terminal asks and pairs again). `tests/test_jobs_auth_progress.py`: the two exact-answer checks of
  `/api/auth/token` now include `"kind": "password"`.
- Web: `cd web && npm ci && npm test && npm run build`: 98 passed (1 new in `tests/devices.test.ts`: the access line);
  build passes.

## Not in this package
Resumable uploads; HTTPS; a "require device keys" switch; renaming agents from LPL. A device key is bound to the
agent id it was paired for: if identity.py merges a computer's old id into a new one, the new id pairs again.
