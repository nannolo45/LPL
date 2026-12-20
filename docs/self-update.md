# Updating LPL from the app

Settings, at the bottom (desktop and phone), under the version line:

- **Check now** / "Up to date (checked at 14:05)": LPL asks the registry whether `ghcr.io/nannolo45/lpl:latest` points
  at another build than the one running. It also looks by itself every 6 hours, and the bell says once when a new
  version is ready.
- **Update now**: downloads the new image, with a progress bar (MB and %) and **Stop**. Stop closes the download;
  the running LPL is untouched. A download that receives nothing for 5 minutes stops by itself ("stalled").
- Then "Restarting LPL with the new version…": a helper container started from the new image
  (`lightphotolibrary-updater`, removed when it ends) stops LPL's container, creates a new one with the same settings
  (ports, folders, environment, user and groups, restart policy, the Docker app's project labels, networks) from the
  new image, starts it and waits until it is healthy (or has stayed up 20 s, at most about 3 minutes). The page reloads
  by itself when the server answers with the new build. The old image is deleted to save space.
- If the new container stops or turns unhealthy, the helper removes it and starts the old one again. Settings and the
  bell then say "The last update did not work…", with the new version's last log lines.
- Once the swap has begun it can't be stopped from the page; it ends on its own either way. If the page waits more
  than 5 minutes it says so and points to the Docker app.

## What the NAS needs, once

`docker-compose.yml` lends LPL the Docker socket and adds LPL's user to the group that may use it:

```yaml
    group_add:
      - "0"          # the socket's group id: stat -c %g /var/run/docker.sock
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock
```

Without these, Settings shows "Updating LPL from here needs a small change on the NAS, once" with **How**; with the
socket but the wrong group it shows the exact `group_add` line, with the number read from the socket.

The socket gives LPL control over the NAS's Docker (it could start any container), so keep `LPL_PASSWORD` set when LPL
can be reached from outside the home network. `LPL_SELF_UPDATE=0` turns the feature off (no checks, no button).

## Details

- Code: `server/lpl/selfupdate.py` (API: `GET /api/update`, `POST /api/update/check|start|stop`, the 6-hourly check,
  the bell), `server/lpl/dockerself.py` (Docker's API over the socket with the standard library; the swap, run as
  `python -m lpl.dockerself swap <container id>` in the helper), `web/src/components/UpdateRow.tsx`,
  `web/src/updateline.ts`.
- The new container keeps only what the compose file set: environment variables, command, labels and health check
  that came from the old image are left out (compared with the old image), so the new image's own apply. Volumes that
  only the image declared keep their old data. Its outcome is `<data>/self-update.json`, read by the new server.
- If the registry can't be reached but a newer image is already on the NAS (pulled by hand), Update uses that.
- An image pinned by digest in the compose file (`…@sha256:…`) is refused: the tag is what moves.
- Tested on 20 Dec 2026 against a real Docker 29 daemon with test images: update (page reloaded on the new build,
  container settings kept, old image removed, bell note), a new build that crashes at start (rolled back, old one
  running, log lines kept), no socket / no group (the right hints). Not yet on the UGREEN NAS; the UGOS Docker app should
  keep seeing the container as part of its project because its `com.docker.compose.*` labels are kept.
