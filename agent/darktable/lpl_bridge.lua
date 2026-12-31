--[[
  lpl_bridge.lua — connects darktable to the LightPhotoLibrary PC agent.

  Install: the agent's --install-bridge copies this file to <darktable config dir>/lua/lightphotolibrary/
  and adds  require "lightphotolibrary/lpl_bridge"  to <darktable config dir>/luarc.
  With darktable's script manager: lighttable > "scripts" module > folder "lightphotolibrary" > start lpl_bridge.
    Windows config dir: %LOCALAPPDATA%\darktable
    Linux config dir:   ~/.config/darktable   (flatpak: ~/.var/app/org.darktable.Darktable/config/darktable)

  How it talks to the agent (plain files, no network):
    <bridge>/request.txt   written by the agent (and request-local.txt by the PC's local library),
                           one command per line, tab separated:
                             open    <image path>    (import if needed and show it in darkroom; first one is shown)
                             import  <image path>    (import only, so it is in the filmstrip)
                             reload  <image path>    (re-read its XMP, after LPL changed rating/labels/tags)
                             refresh <image path> <tab> <version>   (its XMP was changed by an edit in another copy)
                             folder  <folder>        (show this folder in lighttable and the filmstrip)
                             forget  <image path>    (remove it from the darktable library)
    <bridge>/photos.txt    written by the agent: every photo file it keeps on this PC, one path per line. Each time
                           darktable starts, the ones missing from the library that is open are imported, so the
                           series folders are always in lighttable's film roll list (docs/edit-series.md)
    <bridge>/alive         timestamp written every few seconds, so the agent knows the bridge runs
    <bridge>/outbox/<name>.jpg + <name>.done
                           written when you leave an image in darkroom: a rendered preview for LPL
                           and a marker telling the agent to sync the XMP back to the NAS now.
    <bridge>/render.txt    written by the agent while it renders previews for LPL with darktable-cli:
                           job, done, failed, total, ended (0/1), stopped (0/1), current photo (tab separated).
                           Shown here as a darktable background job with a progress bar; its Cancel writes
    <bridge>/render-stop.txt  (the job number), which the agent reads before each batch.
    Its own updates: the agent puts a newer lpl_bridge.lua over this one; the running script notices and swaps itself
    for it, without restarting darktable (see "swapping itself" near the end; docs/agent-self-update.md).
    <bridge> = %LOCALAPPDATA%\LightPhotoLibrary\bridge  (Windows)
               ~/.local/share/lightphotolibrary/bridge  (Linux)
]]

local dt = require "darktable"

local MODULE = "lpl_bridge"

-- What outlives a swap to a newer version of this script. darktable's event table must not be changed while darktable
-- goes through it, so each event is registered once, with a handler that calls whatever HOST.handlers holds now.
local HOST = rawget(_G, "lpl_bridge_host")
if not HOST then
  HOST = { handlers = {}, registered = {} }
  rawset(_G, "lpl_bridge_host", HOST)
end

local function on_event(id, event, fn)
  HOST.handlers[id] = fn
  if HOST.registered[id] then return end
  dt.register_event(id, event, function(...)
    local h = HOST.handlers[id]
    if not h then return end
    HOST.depth = (HOST.depth or 0) + 1  -- no swap while darktable is inside one of our handlers
    local res = table.pack(pcall(h, ...))
    HOST.depth = HOST.depth - 1
    if not res[1] then dt.print_error("[lpl] " .. tostring(res[2])) end
  end)
  HOST.registered[id] = event
end
local stopping = false
local sep = package.config:sub(1, 1)

local function bridge_dir()
  if dt.configuration.running_os == "windows" then
    return (os.getenv("LOCALAPPDATA") or "C:") .. "\\LightPhotoLibrary\\bridge"
  end
  local base = os.getenv("XDG_DATA_HOME")
  if not base or base == "" then base = (os.getenv("HOME") or "") .. "/.local/share" end
  return base .. "/lightphotolibrary/bridge"
end

local BRIDGE = bridge_dir()
local OUTBOX = BRIDGE .. sep .. "outbox"
local REQUEST = BRIDGE .. sep .. "request.txt"
local ALIVE = BRIDGE .. sep .. "alive"

local status  -- defined further down (writes status.txt); declared here so earlier functions can use it

local function log(msg)
  dt.print_log("[lpl] " .. tostring(msg))
end

local function file_exists(p)
  local f = io.open(p, "rb")
  if f then f:close() return true end
  return false
end

local function write_file(p, text)
  local f = io.open(p, "wb")
  if not f then return false end
  f:write(text)
  f:close()
  return true
end

local function norm(p)
  if not p then return "" end
  p = p:gsub("\\", "/")
  if dt.configuration.running_os == "windows" then p = p:lower() end
  return p
end

local function short(path)
  return (tostring(path):match("[^/\\]+$")) or tostring(path)
end

local function image_path(img)
  return img.path .. sep .. img.filename
end

-- images LightPhotoLibrary cares about: the agent's working set, plus the PC's local library folders
-- (listed by the local library in roots-local.txt)
local function watched_roots()
  local roots = { (norm(BRIDGE):gsub("/bridge$", "/work")) }
  local f = io.open(BRIDGE .. sep .. "roots-local.txt", "rb")
  if f then
    for line in f:lines() do
      line = line:gsub("[\r\n]", "")
      if line ~= "" then table.insert(roots, (norm(line):gsub("/$", ""))) end
    end
    f:close()
  end
  return roots
end

local function in_working_set(img)
  if not img then return false end
  local p = norm(img.path)
  for _, root in ipairs(watched_roots()) do
    if p == root or p:sub(1, #root + 1) == root .. "/" then return true end
  end
  return false
end

-- Photos this script has handled, by path. darktable's import returns the existing image when the file
-- is already in the library, so there is no need to walk the whole library (with tens of thousands of
-- images that took minutes and froze darktable).
local known = {}

local function find_image(path)
  return known[norm(path)]
end

local function import(path)
  local img = known[norm(path)]
  if img then return img, false end
  local ok, res = pcall(dt.database.import, path)
  if ok and res then
    known[norm(path)] = res
    return res, true
  end
  log("import failed: " .. tostring(res))
  return nil, false
end

local function reload_sidecar(img)
  local xmp = image_path(img) .. ".xmp"
  if file_exists(xmp) then
    local ok, err = pcall(function() img:apply_sidecar(xmp) end)
    if not ok then log("apply_sidecar failed: " .. tostring(err)) end
  end
end

-- Lighttable must be showing the photo's folder for darktable to open it: darktable enters the darkroom on the
-- selected (or hovered) image, counts a selection only among the images of the current collection, and refuses
-- without an error when that gives nothing. So: collect the working copy's folder, select the photo, then switch.
local function film_rule(folder)
  local rule = dt.gui.libs.collect.new_rule()
  rule.mode = "DT_LIB_COLLECT_MODE_AND"
  rule.item = "DT_COLLECTION_PROP_FILMROLL"
  rule.data = folder
  return rule
end

local function shows_folder(folder)
  local rules = dt.gui.libs.collect.filter()
  return #rules == 1 and tostring(rules[1].item) == "DT_COLLECTION_PROP_FILMROLL" and norm(rules[1].data) == norm(folder)
end

local function version_at_least(major, minor)
  local a, b = tostring(dt.configuration.version):match("(%d+)%.(%d+)")
  a, b = tonumber(a) or 0, tonumber(b) or 0
  return a > major or (a == major and b >= minor)
end

-- darktable 5.8 treats a collection set by a script as typed in, and then lists only the film roll that matches: the
-- other series would be missing from the left panel. A collection it goes back to keeps the whole list, so the folder is
-- set, then the collection from before, and then darktable goes back to the folder. It only does so in lighttable: a
-- folder set in the darkroom gets its whole list when lighttable comes next.
local narrowed = nil
local function collect_folder(folder)
  local ok, err = pcall(function()
    if shows_folder(folder) and narrowed ~= folder then return end
    narrowed = nil
    local before = dt.gui.libs.collect.filter()
    dt.gui.libs.collect.filter({ film_rule(folder) })
    if not version_at_least(5, 8) then return end
    if dt.gui.current_view() ~= dt.gui.views.lighttable then narrowed = folder return end
    if #before == 0 or shows_folder(before[1].data) then before = { film_rule("%") } end
    pcall(function()
      dt.gui.libs.collect.filter(before)
      dt.gui.action("lib/collect/jump back to previous collection", "", "", 1.0)
    end)
    if not shows_folder(folder) then dt.gui.libs.collect.filter({ film_rule(folder) }) end
  end)
  if not ok then status("could not show the working folder in lighttable: " .. tostring(err)) end
end

local function show(img, folder)
  local ok, err = pcall(function()
    if dt.gui.current_view() == dt.gui.views.darkroom then
      if folder then collect_folder(folder) end
      dt.gui.views.darkroom.display_image(img)
      return
    end
    collect_folder(folder or img.path)
    dt.gui.selection({ img })
    dt.gui.current_view(dt.gui.views.darkroom)
  end)
  if not ok then
    status("display failed: " .. tostring(err))
    return false
  end
  -- the switch can take a moment (it is handed to darktable's own loop)
  for _ = 1, 10 do
    local okv, view = pcall(function() return dt.gui.current_view() end)
    if okv and view == dt.gui.views.darkroom then return true end
    if not pcall(dt.control.sleep, 200) then break end
  end
  local okv, view = pcall(function() return dt.gui.current_view() end)
  if okv and view == dt.gui.views.darkroom then return true end
  status("darktable stayed in " .. tostring(okv and view and view.id or "another view") .. ": it did not enter the darkroom")
  return false
end

-- the photo's entry for version n (darktable's duplicates share the file)
local function find_version(path, n)
  local dir, name = path:match("^(.*)[/\\]([^/\\]+)$")
  if not dir then return nil end
  for i = 1, #dt.films do
    local film = dt.films[i]
    if norm(film.path) == norm(dir) then
      for k = 1, #film do
        if film[k].filename == name and film[k].duplicate_index == n then return film[k] end
      end
    end
  end
  return nil
end

local current = HOST.current  -- the photo open in the darkroom; after a swap: the one that was open before it
HOST.current = nil

-- the agent changed a sidecar because another copy of the photo (in another series' folder) was edited: read it again,
-- also when that copy is open in the darkroom. Only darktable 5.8 and later can (before, it hangs on the photo the
-- darkroom showed last), so the agent makes such copies only there.
local function refresh(path, n)
  if not file_exists(path) then return end
  local img = find_version(path, n)
  if not img then pcall(dt.database.import, path) return end  -- not in the library yet, or a new version
  local xmp = path .. ".xmp"
  if n > 0 then xmp = path:gsub("(%.[^./\\]+)$", string.format("_%02d%%1", n)) .. ".xmp" end
  local ok, err = pcall(function() img:apply_sidecar(xmp) end)
  status(ok and ("took over the edit of " .. short(path)) or ("could not read " .. short(xmp) .. ": " .. tostring(err)))
end

local function forget(path)
  local img = find_image(path)
  if not img then
    local f = io.open(path, "rb")  -- only look it up if the file is still there
    if not f then return end
    f:close()
    img = import(path)
    if not img then return end
  end
  known[norm(path)] = nil
  local ok = pcall(function() dt.database.remove(img) end)
  if not ok then pcall(function() dt.database.delete(img) end) end
end

-- export a rendered preview of an image we were editing and tell the agent it is done
local jpeg = nil
local function export_done(img)
  if not in_working_set(img) then return end
  local name = img.filename
  local jpg = OUTBOX .. sep .. name .. ".jpg"
  local ok, err = pcall(function()
    if not jpeg then jpeg = dt.new_format("jpeg") end
    jpeg.max_width = 1920
    jpeg.max_height = 1920
    pcall(function() jpeg.quality = 88 end)
    jpeg:write_image(img, jpg)
  end)
  if not ok then log("preview export failed: " .. tostring(err)) end
  write_file(OUTBOX .. sep .. name .. ".done", image_path(img))
end

-- status.txt: what the bridge did, shown on LightPhotoLibrary's Working set page (last 25 lines)
local STATUS = BRIDGE .. sep .. "status.txt"
local status_lines = {}
status = function(msg)
  table.insert(status_lines, os.date("%H:%M:%S") .. " " .. tostring(msg))
  while #status_lines > 25 do table.remove(status_lines, 1) end
  write_file(STATUS, table.concat(status_lines, "\n") .. "\n")
  log(msg)
end

-- Requests are read by the background loop (plain file reading only) and carried out on darktable's
-- main thread, from darktable's own events. Calling darktable (import, switching to darkroom) from the
-- background thread can deadlock darktable on Windows.
local pending = {}
local announced = false

local function read_requests(request_file)
  if not file_exists(request_file) then return end
  local f = io.open(request_file, "rb")
  if not f then return end
  local text = f:read("*a") or ""
  f:close()
  os.remove(request_file)
  for line in text:gmatch("[^\r\n]+") do
    local cmd, path = line:match("^(%w+)\t(.+)$")
    if cmd then
      table.insert(pending, { cmd = cmd, path = path })
      status("request: " .. cmd .. " " .. short(path))
    end
  end
end

local function collect()
  read_requests(REQUEST)
  read_requests(BRIDGE .. sep .. "request-local.txt")
end

local function carry_out()
  if #pending == 0 then return end
  local todo = pending
  pending = {}
  announced = false
  local first, folder = nil, nil
  for _, r in ipairs(todo) do
    if r.cmd == "open" or r.cmd == "import" then
      local img = import(r.path)
      if img then
        status("imported " .. short(r.path))
        reload_sidecar(img)
        if r.cmd == "open" then first = img end  -- the latest open wins
      else
        status("could not import " .. short(r.path) .. " (see darktable log)")
      end
    elseif r.cmd == "reload" then
      local img = import(r.path)
      if img then reload_sidecar(img) end
    elseif r.cmd == "refresh" then
      local path, n = r.path:match("^(.-)\t(%d+)$")
      if path then refresh(path, tonumber(n)) end
    elseif r.cmd == "folder" then
      folder = r.path
    elseif r.cmd == "forget" then
      forget(r.path)
    end
  end
  if first then
    status("opening in darkroom: " .. short(first.filename))
    if show(first, folder) then status("opened " .. short(first.filename)) end
  elseif folder then
    collect_folder(folder)
  end
end

-- The agent's folders belong in the film roll list of whichever library is open: darktable started from the start menu
-- opens its own one, not the one a photo was sent to. Once after each start: import the agent's photos this library
-- lacks, a few at a time so darktable stays usable, and drop entries of photos that have been released since.
local PHOTOS = BRIDGE .. sep .. "photos.txt"
local missing = nil  -- paths still to import; nil: not looked yet

local function complete_library()
  if not missing then
    local f = io.open(PHOTOS, "rb")
    if not f then return end  -- an older agent, or one that has not started yet
    local kept, order = {}, {}
    for line in f:lines() do
      line = line:gsub("[\r\n]", "")
      if line ~= "" then
        kept[norm(line)] = true
        table.insert(order, line)
      end
    end
    f:close()
    local work, here, gone = norm(BRIDGE):gsub("/bridge$", "/work"), {}, {}
    for i = 1, #dt.films do
      local film = dt.films[i]
      local dir = norm(film.path)
      if dir == work or dir:sub(1, #work + 1) == work .. "/" then
        for k = 1, #film do
          local path = film.path .. sep .. film[k].filename
          if kept[norm(path)] then
            here[norm(path)] = true
          elseif film[k] ~= current and (path:find("[\128-\255]") or not file_exists(path)) then
            -- (Lua may not be able to open a path with accents on Windows: there the agent's list decides alone)
            table.insert(gone, film[k])
          end
        end
      end
    end
    missing = {}
    for _, path in ipairs(order) do
      if not here[norm(path)] then table.insert(missing, path) end
    end
    for _, img in ipairs(gone) do pcall(function() dt.database.delete(img) end) end  -- from the library only
    if #missing + #gone > 0 then
      status(#missing .. " photos to add to this library, " .. #gone .. " released ones removed")
    end
  end
  for _ = 1, math.min(5, #missing) do
    import(table.remove(missing, 1))
    if #missing == 0 then status("every series folder is in the film roll list") end
  end
end

local busy = false
local last_tick = 0
local rearm = nil  -- set by the loop below
-- While darktable starts and loads its first photo, importing or changing the collection crashes it (5.4: a segfault
-- every time). Requests wait until 3 seconds after that photo is shown (20 seconds after the start if none comes).
local ready_at = HOST.loading and 0 or os.time() + 20

-- previews LPL has this PC render with darktable-cli: a background job in darktable (bottom of the left panel)
-- with a progress bar and Cancel, and a message when it ends
local RENDER = BRIDGE .. sep .. "render.txt"
local RENDER_STOP = BRIDGE .. sep .. "render-stop.txt"
local render_job, render_id = nil, nil

local function render_tick()
  local f = io.open(RENDER, "rb")
  if not f then return end
  local line = f:read("*l") or ""
  f:close()
  local job, done, failed, total, ended, stopped_ = line:match("^(%d+)\t(%d+)\t(%d+)\t(%d+)\t(%d)\t(%d)")
  if not job then return end
  done, failed, total = tonumber(done), tonumber(failed), tonumber(total)
  if ended == "0" then
    if render_job == nil or render_id ~= job then
      if render_job then pcall(function() render_job.valid = false end) end
      local ok, j = pcall(dt.gui.create_job, "LPL: rendering " .. total .. " previews with darktable", true,
        function(_) write_file(RENDER_STOP, job); dt.print("LPL: stopping the previews after the photos in hand") end)
      if ok then render_job, render_id = j, job else status("no background job for rendering: " .. tostring(j)) end
    end
    if render_job and total > 0 then
      pcall(function() render_job.percent = math.min(1, (done + failed) / total) end)
    end
  elseif render_job and render_id == job then  -- ended: only a job shown in this session gets the message
    pcall(function() render_job.valid = false end)
    render_job, render_id = nil, nil
    pcall(dt.print, "LPL: " .. (stopped_ == "1" and "previews stopped, " or "previews updated: ") .. done .. " rendered" ..
      (failed > 0 and (", " .. failed .. " failed (see the agent's log)") or ""))
  end
end

-- background loop: alive + read requests only
local function tick_bg()
  write_file(ALIVE, tostring(os.time()))
  pcall(render_tick)
  local ok, err = pcall(collect)
  if not ok then status("reading requests failed: " .. tostring(err)) end
  if #pending > 0 and not announced then
    announced = true
    status("waiting for darktable: move the mouse over darktable's window to open it")
  end
end

-- darktable's events (main thread): carry out what's waiting
local function tick(from_activity)
  local now = os.time()
  if from_activity and rearm then pcall(rearm) end
  if from_activity and now - last_tick < 1 and #pending == 0 then return end
  if busy or now < ready_at then return end
  busy = true
  last_tick = now
  write_file(ALIVE, tostring(now))
  local ok, err = pcall(function() collect(); carry_out(); complete_library() end)
  if not ok then status("request failed: " .. tostring(err)) end
  busy = false
end

-- Linux: the agent calls this over D-Bus (org.darktable.service.Remote.Lua) right after it has written a request,
-- so a photo opens at once instead of waiting for the mouse to move over darktable's window
_G.lpl_bridge_poke = function()
  status("woken by the agent")
  last_tick = 0  -- there is a request, also when the last look was less than a second ago
  tick(true)
end

status("loaded in darktable " .. tostring(dt.configuration.version) .. ", Lua API " .. tostring(dt.configuration.api_version_string))
write_file(ALIVE, tostring(os.time()))
write_file(BRIDGE .. sep .. "darktable-version.txt", tostring(dt.configuration.version))

-- leaving an image in darkroom (switching image or view) = finished editing it for now
local ok_ev, err_ev = pcall(function()
  on_event(MODULE .. "_loaded", "darkroom-image-loaded", function(event, ...)
    local args = { ... }
    local img = args[#args]
    if current and img and current ~= img then export_done(current) end
    current = img
    ready_at = math.min(ready_at, os.time() + 3)
    tick(true)
  end)
  on_event(MODULE .. "_view", "view-changed", function(event, old_view, new_view)
    if old_view == dt.gui.views.darkroom and current then
      export_done(current)
      current = nil
    end
    if new_view == dt.gui.views.lighttable and narrowed then
      if shows_folder(narrowed) then collect_folder(narrowed) else narrowed = nil end
    end
    tick(true)
  end)
end)
if not ok_ev then status("could not register darkroom events: " .. tostring(err_ev)) end

-- main loop: check for requests every second in the background.
-- A chain of short background jobs (each one checks, sleeps, and schedules the next). If the chain stalls,
-- any activity in darktable starts a new one (see rearm below); an older chain stops when a newer one exists.
local rounds = 0
local chain = 0
local swap_if_newer  -- defined below
local last_round = 0
local function round(my_chain)
  if dt.control.ending or stopping or my_chain ~= chain then return end
  last_round = os.time()
  rounds = rounds + 1
  if rounds <= 2 then status("background loop running (round " .. rounds .. ")") end
  local ok, err = pcall(function()
    tick_bg()
    swap_if_newer()
    if stopping then return end  -- the new version has its own loop
    dt.control.sleep(1000)
  end)
  if not ok then status("background loop error: " .. tostring(err)) end
  if not dt.control.ending and not stopping and my_chain == chain then
    local ok2, err2 = pcall(dt.control.dispatch, round, my_chain)
    if not ok2 then status("background loop stopped: " .. tostring(err2)) end
  end
end

local last_rearm = 0
local function start_loop(why)
  chain = chain + 1
  last_round = os.time()
  last_rearm = os.time()
  local ok, err = pcall(dt.control.dispatch, round, chain)
  if ok then status("background loop scheduled" .. (why and (" (" .. why .. ")") or ""))
  else status("no background loop (" .. tostring(err) .. ")") end
end

-- called on darktable activity: restart the loop if it hasn't run for a while
rearm = function()
  local now = os.time()
  if now - last_round > 5 and now - last_rearm > 10 then
    start_loop("restarted: it had stopped")
  end
end

-- swapping itself for a newer version: the agent (or its installer) has put another lpl_bridge.lua over this one.
-- The new text must be the same at two looks (not half written) and must compile. If it fails while starting, this
-- version goes on, and that text is not tried again.
local SELF = debug.getinfo(1, "S").source:match("^@(.+)$")
local function read_self()
  local f = SELF and io.open(SELF, "rb")
  if not f then return nil end
  local text = f:read("*a")
  f:close()
  return text
end
local loaded_text = HOST.loading or read_self()
HOST.loading = nil
local seen_text, bad_text = nil, nil
local last_look = os.time()

swap_if_newer = function()
  local now = os.time()
  if now - last_look < 3 or not loaded_text then return end
  last_look = now
  local text = read_self()
  if not text or text == "" or text == loaded_text or text == bad_text then seen_text = nil return end
  if text ~= seen_text then seen_text = text return end
  if busy or #pending > 0 or render_job or (HOST.depth or 0) > 0 then return end  -- something under way: next time
  local chunk, err = load(text, "@" .. SELF)
  if not chunk then
    bad_text = text
    status("new version of the bridge not used, it does not compile: " .. tostring(err))
    return
  end
  local old_handlers, old_poke, old_stop = {}, _G.lpl_bridge_poke, HOST.stop
  for k, v in pairs(HOST.handlers) do old_handlers[k] = v end
  stopping = true
  HOST.handlers, HOST.current, HOST.loading = {}, current, text
  local ok, res = pcall(chunk)
  if ok then
    pcall(dt.print, "LPL: the darktable script was updated")
    return
  end
  stopping = false
  if HOST.stop ~= old_stop then pcall(HOST.stop) end  -- whatever the new one had started
  HOST.handlers, HOST.current, HOST.loading, HOST.stop = old_handlers, nil, nil, old_stop
  _G.lpl_bridge_poke = old_poke
  bad_text = text
  status("new version of the bridge failed to start, going on with the old one: " .. tostring(res))
end

HOST.stop = function() stopping = true end
start_loop()

-- backup: also check whenever you use darktable (hover, select, change collection), in case the loop stalls
for _, ev in ipairs({ "mouse-over-image-changed", "selection-changed", "collection-changed", "pixelpipe-processing-complete" }) do
  pcall(on_event, MODULE .. "_" .. ev, ev, function()
    if ev == "pixelpipe-processing-complete" then ready_at = math.min(ready_at, os.time() + 3) end
    tick(true)
  end)
end

-- what darktable's script manager needs to list, start and stop this script
local script_data = {}
script_data.metadata = {
  name = "lpl_bridge",
  purpose = "connects darktable to LightPhotoLibrary: opens photos sent from the library and reports when you are done",
  author = "LightPhotoLibrary",
  help = "https://github.com/nannolo45/LPL",
}
script_data.destroy = function()
  -- the script manager may hold the table of the version darktable started with: stop the one that runs now
  if HOST.stop then HOST.stop() end
  for id, event in pairs(HOST.registered) do pcall(dt.destroy_event, id, event) end
  HOST.handlers, HOST.registered = {}, {}
  status("stopped by the script manager")
end
script_data.destroy_method = "clean"
script_data.restart = nil
script_data.show = nil
return script_data
