-- lpl_bridge.lua swaps itself for a newer lpl_bridge.lua put over it while darktable runs: events are registered once,
-- the old loop ends, a broken version is not used, and the script manager's stop reaches the version that runs.
-- Run by tests/test_bridge_lua.py: lua5.4 bridge_swap_check.lua <bridge.lua> <home>
local source, home = arg[1], arg[2]
local prints, queued, events, registrations = {}, {}, {}, 0
local clock = 1000
os.time = function() return clock end
local views = { darkroom = { id = "darkroom" }, lighttable = { id = "lighttable" } }
package.preload["darktable"] = function()
  return {
    configuration = { running_os = "linux", version = "5.8.0", api_version_string = "9.6.0" },
    print_log = function() end, print_error = function(m) prints[#prints + 1] = m end,
    print = function(m) prints[#prints + 1] = m end,
    gui = { views = views, create_job = function() return { valid = true } end },
    control = { ending = false, sleep = function() end, dispatch = function(f, ...) queued[#queued + 1] = { f, { ... } } end },
    register_event = function(id, ev, f) assert(not events[id], "registered twice: " .. id); events[id] = f; registrations = registrations + 1 end,
    destroy_event = function(id) events[id] = nil end,
    new_format = function() return { write_image = function() end } end,
    database = {},
  }
end
local bridge = home .. "/.local/share/lightphotolibrary/bridge"
os.execute("mkdir -p '" .. bridge .. "/outbox'")
local function put(p, text) local f = assert(io.open(p, "wb")); f:write(text); f:close() end
local function get(p) local f = io.open(p, "rb"); if not f then return "" end; local t = f:read("*a"); f:close(); return t end
local function check(cond, what) if not cond then io.stderr:write("FAILED: " .. what .. "\n" .. get(bridge .. "/status.txt")); os.exit(1) end end
local function rounds(n) for _ = 1, n do clock = clock + 4; local q = queued; queued = {}; for _, x in ipairs(q) do x[1](table.unpack(x[2])) end end end

local original = get(source)
local script = home .. "/lpl_bridge.lua"
put(script, original)
local first = dofile(script)
local n = registrations
rounds(3)
check(#prints == 0 and #queued == 1, "the same file: nothing happens")

local img = { path = home .. "/.local/share/lightphotolibrary/work", filename = "1_a.raf" }
events["lpl_bridge_loaded"]("darkroom-image-loaded", true, img)
put(script, (original:gsub("^", "RUNNING = 2\n")))
rounds(1)
check(RUNNING == nil, "one look is not enough")
rounds(2)
check(RUNNING == 2 and prints[#prints]:find("updated"), "the new version runs, and darktable says so")
check(registrations == n, "events are not registered again")
check(#queued == 1, "one loop, the new one's")
events["lpl_bridge_view"]("view-changed", views.darkroom, views.lighttable)
check(get(bridge .. "/outbox/1_a.raf.done") ~= "", "the photo open in the darkroom was carried over")

put(script, "this is not lua")
rounds(4)
check(get(bridge .. "/status.txt"):find("does not compile"), "a broken file is refused")
put(script, "FAILED_START = (FAILED_START or 0) + 1\n" .. original:gsub("start_loop%(%)\n\n%-%- backup", "start_loop()\nerror('boom')\n\n-- backup"))
rounds(6)
check(FAILED_START == 1, "a version that fails while starting is tried once")
check(#queued == 1, "still one loop")
put(bridge .. "/alive", "")
rounds(1)
check(get(bridge .. "/alive") == tostring(clock), "and the old version goes on")
put(bridge .. "/request.txt", "forget\t/nowhere\n")
_G.lpl_bridge_poke()
check(get(bridge .. "/request.txt") == "" and get(bridge .. "/status.txt"):find("request: forget"), "poke reaches the running version")

put(script, (original:gsub("^", "RUNNING = 3\n")))
rounds(3)
check(RUNNING == 3, "a good version after the bad ones")
first.destroy()
rounds(2)
check(#queued == 0 and next(events) == nil, "stopped from the script manager, with the first version's table")
dofile(script)
check(#queued == 1 and next(events) ~= nil, "and started again")
print("ok")
