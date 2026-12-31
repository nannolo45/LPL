# Host from this PC (no NAS)

For someone who has no NAS, only a Windows (or Linux) PC with the photos and darktable. While that PC is on, the
phone (browser, the LightPhotoLibrary app, the darktable Android app) and other PCs use LPL exactly as with a NAS:
library, folders, board, strip, series, tags, filters, previews, "Edit in darktable" with the device picker, the
Devices page, versions (R17), exports (R18), shared styles (R11), LUT files (R19), device keys (R7).

Part 1 is the technical notes. Part 2 is a step-by-step guide to give to the person who owns the PC.

---

## Part 1: technical notes

### What runs
The PC agent's bundled server runs in a new mode, `LPL_MODE=host`. It is the NAS server, same code, same endpoints;
`config.host` only changes these things:

| | NAS mode | local mode (laptop library) | **host mode** |
|---|---|---|---|
| Photo folders | one, `PHOTO_ROOT` | several, added in the web app | several (`scanner.roots()`, `config.multi_root`), chosen in the agent's setup (`LPL_ROOTS`, each added once) and in Settings on the PC itself |
| Web app | NAS | "this PC", no devices, no phone hand-off | NAS (status `mode: "host"`) |
| Agents, jobs, checkout, XMP post, previews, tokens, versions, exports, shared, LUTs | yes | no | yes, unchanged |
| darktable on that PC | through the agent, on copies | in place | **in place**, see below |
| Listens on | 0.0.0.0 (Docker) | 127.0.0.1:8090 | 0.0.0.0:8080 (`host_port`), **only with a password** |

The local library (8090) is not started while the PC hosts: the hosted library is that PC's library
(open `http://localhost:8080` on it).

### The hosting PC edits in place
The agent on the hosting PC heartbeats to its own server like to a NAS (`http://127.0.0.1:<port>`, pairs with the
host password and keeps its own key). Its id is given to the server as `LPL_HOST_AGENT`. Then:

- `POST /api/jobs` addressed to that agent (`edit`, `open`): no job is stored; `hosting.in_place()` opens the
  originals in darktable through `localedit` (the same Lua bridge and `request-local.txt` as the local library).
  `sync`, `release`, `forget`: nothing to do. `render` jobs are queued as usual (the agent renders with darktable-cli).
- An **unaddressed** job (several PCs online, none chosen) taken by the hosting PC's agent in a heartbeat is marked
  done and handled in place; it is never handed out, so the host never copies its own photos to itself.
- darktable is started with its **own default library** (`LPL_DT_LIBRARY=default`: no `--library`), the one the PC's
  owner uses anyway, so his photos are not imported into a second library.
- darktable's edits reach LPL by the XMP next to the photo: at once when he leaves the image in darkroom (the bridge
  exports a rendered preview; `localedit` reads it and the XMP) and otherwise at the next scan (every 5 minutes).
  They are recorded as edits of the hosting PC (`source "agent"`, agent id = `LPL_HOST_AGENT`), so the phone's edit
  list says "on Desktop", not "outside LightPhotoLibrary".
- An XMP posted by the phone or another PC is written next to the original (merge rule as on a NAS); if darktable on
  the host runs with the bridge, it is told to re-read that sidecar (`reload`), so an open image does not keep its old
  history.

Other PCs (a laptop) connect as agents to `http://<host-address>:8080` exactly as to a NAS and get copies.

### Previews
Made by the server on the PC (faster than a NAS), stored in the agent's data folder
(`%LOCALAPPDATA%\LightPhotoLibrary\host-library\previews`, Linux `~/.local/share/lightphotolibrary/host-library`).
The first pass runs in the background in 2 threads at low priority (`LPL_LOW_PRIORITY=1`: Windows
`THREAD_PRIORITY_BELOW_NORMAL`, Linux `nice 10` per thread), so the PC stays usable. Received exports (R18) go to
`host-library\exports` unless Settings › Exports folder gives an absolute folder.

### Security
- Host mode refuses to listen beyond localhost without a password (`hosting.check_bind`, at server start and in the
  agent: the setup asks until one is given; `start_host_library` refuses an empty one).
- Every `/api/` call needs the password, the web login or a device key (unchanged).
- The folder settings (`/api/library/folders`, `/api/fs/list`) answer only to requests made on the PC itself:
  client 127.0.0.1/::1 **and** no proxy header (`X-Forwarded-For`, `Forwarded`, `X-Forwarded-Host`,
  `Tailscale-User-Login`), so the phone cannot browse the PC's disks even with the password, also not through
  `tailscale serve`. 403 otherwise.
- Settings › Devices & library says where it listens ("all network connections of this PC, port 8080. Password
  required.") and lists the addresses.
- Windows firewall: the installer asks once (skipped when the rule exists) and adds, as administrator:
  ```
  netsh advfirewall firewall add rule name="LightPhotoLibrary host" dir=in action=allow protocol=TCP localport=8080 profile=any remoteip=LocalSubnet,100.64.0.0/10
  ```
  i.e. the home network and Tailscale addresses only. To remove it:
  `netsh advfirewall firewall delete rule name="LightPhotoLibrary host"`. Windows may still show its own "allow
  access" window the first time the agent listens: allow **private networks** only.
- Linux: with ufw, `sudo ufw allow from 192.168.0.0/16 to any port 8080 proto tcp` and
  `sudo ufw allow in on tailscale0 to any port 8080 proto tcp`.

### Addresses shown (`GET /api/host`)
`{hosting, bind, port, password, on_this_pc, addresses: [{kind: "lan" | "tailscale", url, qr}]}`. LAN addresses
from the default route and the host name; Tailscale's from `tailscale status --json` (IPv4 and the MagicDNS name)
and any 100.64.0.0/10 address. `qr` is an SVG made with `segno` (pure Python, added to `server/requirements.txt`;
without it the page shows no QR). The web app shows it as an image (`data:` URL), never as markup.

### When the PC sleeps or is off
Nothing in the server assumes a NAS that is always on: the phone shows LPL offline as for a NAS that is off; the
darktable app keeps the photos already on the phone editable and sends its edits when the host answers again
(retries, jobs re-handed after `JOB_RETRY_SECONDS`). Checked: the server keeps all state in its data folder and
picks up XMP changes made while it was off at the next scan.

### Config (agent.json)
`host` (false), `host_port` (8080), `host_folders` ([]), `host_password`. Set by `lpl-agent.exe --setup` (the first
question). While `host` is on, the agent's `server` is `http://127.0.0.1:<host_port>`.

### Tests
- `server/tests/test_host_mode.py`: bind refused without password (unit and a real `python -m lpl.main`); a real
  host-mode server in a subprocess with two folders: password needed, status, folders only from the PC itself, the
  phone agent's job / checkout / original / XMP post written in place, the host PC's edit opening darktable (a stand-in
  script) on the original without `--library`, an unaddressed job not handed out to anyone after the host took it,
  darktable's in-place edit recorded as the host PC's; the agent never hosting without a password and keeping its key.
- `web/tests/hosting.test.ts`: the bind line, address order, QR as image source.

### Not done / limits
- Not tried on a real Windows PC or a real phone here (Linux build workspace only).
- If darktable on the host has a photo open **without** the bridge running while the phone posts an edit,
  darktable's library keeps its older history and may write it back later. Turn on darktable's preference
  "look for updated XMP files on startup" on the hosting PC.
- No https by default (browsers install the web app only over https): `tailscale serve --bg 8080` on the PC gives
  an `https://<pc>.<tailnet>.ts.net` address, as in the README.
- Changing the folders, password or port from the web app is not possible (only folders, on the PC itself);
  password and port: run the agent's setup again.

---

## Part 2: setting it up (guide for the PC's owner)

You need: the Windows PC with your photos and darktable, your Android phone, about 30 minutes.

**1. Install the LightPhotoLibrary agent on the PC**
1. Download `lpl-agent-windows.zip` from the LightPhotoLibrary page on GitHub (Releases → "Windows agent").
2. Unzip it. Double-click `install-windows.cmd`.
3. First question: "Host my library for my other devices?" → type **y** and Enter.
4. Photo folders: type the folder(s) with your photos, e.g. `D:\Photos` (several: separate them with `;`).
   Enter alone takes your Pictures folder.
5. Password: choose one (you will type it once on the phone). It is required.
6. Port: just press Enter (8080).
7. darktable: press Enter if it shows the right program.
8. "Allow your phone and other PCs to reach this PC's library through the Windows firewall?" → **Enter** (yes),
   then **Yes** in the Windows window that asks for permission. If Windows later shows "Allow access?" for
   lpl-agent, tick **Private networks** and allow.
9. Restart darktable once. If darktable shows a **scripts** module in the lighttable: folder
   *lightphotolibrary* → start *lpl_bridge* (only once).

**2. Check it on the PC**
Double-click **LightPhotoLibrary (this PC)** on the desktop (or open `http://localhost:8080`), log in with your
password. The first time it makes small previews of all photos; this takes a while (it runs slowly on purpose so
the PC stays usable). Open the gear → **Devices & library**: at the top you see the addresses for the phone and
QR codes.

**3. Tailscale (to use it away from home, too)**
1. On the PC: install Tailscale from tailscale.com/download and sign in.
2. On the phone: install **Tailscale** from the Play Store and sign in with the **same** account.
3. On the PC, reload Settings › Devices & library: a "Tailscale" address appears (e.g. `http://100.x.y.z:8080`).
   At home on the Wi-Fi the "Home network" address works too, without Tailscale.

**4. Open the library on the phone**
1. Scan the QR code (Tailscale one) with the phone's camera, or type the address in Chrome.
2. Log in with your password. Optional: Chrome menu → **Add to Home screen**.

**5. The darktable app and the LightPhotoLibrary app on the phone**
1. In LPL on the phone, open a photo and tap **Edit on this phone**. The first time it shows where to download
   the darktable app: install it (allow installing from Chrome when Android asks).
2. Install the LightPhotoLibrary app the same way if you want LPL as an app (optional; the browser works too).
   In the app, give it the same address and your password.
3. Tap **Edit on this phone** again: the darktable app opens with the photo (the link carries the address). If it
   asks for a password, type the library's password. Your edits go back to the PC by themselves.

**6. Everyday use**
- The PC must be on (not asleep) for the phone to see the library. Windows Settings → System → Power: set
  "When plugged in, put my device to sleep after" to **Never** (or a long time) if you want it always reachable.
- When the PC is off, photos already in the darktable app stay editable; the edits are sent when the PC is back.
- Edit on the PC as always in darktable; the phone sees the edits.
- "Edit in darktable" on the phone → choose your PC: darktable opens the photo on the PC.

## With a NAS: do not host (31 Dec 2026)
A PC that hosts reports only to its own library, so LightPhotoLibrary on the NAS shows it as offline. To go back: run the
installer (or `lpl-agent.exe --setup` and restart the agent), answer **n** to "Host the library on this PC?" and give the
NAS's address. Setup drops the hosting password and key, and puts `shared.json` and `luts.json` aside (`.old`): they hold
item numbers of the other library. The hosted library itself stays in `host-library`.
