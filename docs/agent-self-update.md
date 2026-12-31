# The PC agent updates itself, and the darktable script with it

From agent 0.4.0 on, nothing has to be installed by hand any more: not the agent, not `lpl_bridge.lua`.

1. Every push to main that touches the agent, server or web app runs the agent's tests, builds the Windows agent and
   refreshes the release `agent-latest`: `lpl-agent-windows.zip`, `lpl-agent-files.zip` (the plain files) and, last,
   `agent-update.json` (version, commit, SHA-256 of everything).
2. The agent reads `agent-update.json` 30 seconds after it starts, every hour, and when darktable has just been opened.
   It updates when the version there is higher than its own, or when the version is the same but a file differs (the
   darktable script, on Linux also the agent). **Raise `VERSION` in `lpl_agent.py` for a change that Windows PCs must
   get in the .exe**; a change of the darktable script alone needs no new number.
3. It downloads in the background, checks the checksums and starts the new version once with `--version`. Then it
   waits until nothing is under way (no copy, sync, render, or move to the NAS), swaps the files and restarts itself.
   On Linux it stays the same process (`exec`), so systemd does not close a darktable that the agent had opened.
4. The new agent puts its `lpl_bridge.lua` into darktable's config folder. The script that runs in darktable sees the
   other file within a few seconds and swaps itself for it, without a restart of darktable, and darktable shows "LPL: the
   darktable script was updated". A new script that does not compile or fails while starting is not used: the old
   one goes on.

If a new agent crashes at start, or stops three times before it gets through its first round, the version before comes
back and that build is not tried again. LPL's Devices tab says so, under the PC's details.

- First time: agents before 0.4.0 can't do this, so each PC needs one last manual install, and one restart of darktable.
- Switch off: `"auto_update": false` in `agent.json`, then restart the agent.
- Only the copy an installer made updates itself (`…/lightphotolibrary/agent`), never a source checkout.
- exiftool and the start-up entries (systemd unit, Windows shortcuts) are not updated; the installer does that.
- Trust: the agent runs what this repo's `agent-latest` release holds. Whoever can push to main can change it. The
  checksums catch broken downloads, not a taken-over GitHub account.
- State: `update.json` and `update/` in the agent's data folder. Code: "updating itself" in `lpl_agent.py`,
  "swapping itself" in `lpl_bridge.lua`, `agent/make-update.py`. Tests: `test_agent_update.py`, `test_bridge_lua.py`.
- 0.5.1: an expired certificate in Windows' own store no longer stops updates ("CERTIFICATE_VERIFY_FAILED"): the agent
  tries again with the certificates it brings (certifi). Agents before that need one more manual install on such a PC.
