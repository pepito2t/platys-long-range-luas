-- compare.lua: one telemetry script alone in a Lua state, driven through one session with the
-- same mocked EdgeTX radio and ExpressLRS sensors, so scripts can be compared on equal terms.
--   lua5.2    compare.lua <script> <src|strip> <luac> <ext dir> [inav view 0|1|2]
--   lua5.3-32 compare.lua ...                       (EdgeTX 2.11+, 32-bit numbers)
-- <script>: flight | recovr | inav (iNavFlight/LuaTelemetry 1.7.5) |
--           gpsqr (alufers/edgetx-gps-qrcode release 1.0.0, GPSqrI.lua) |
--           gpsqr_master (its latest source, INVERTED = true like GPSqrI)
-- <ext dir>: folder holding the clones of those two repos and the release file.
--
-- How EdgeTX 2.10 calls a telemetry script (radio/src/lua/interface.cpp, luaTask): every cycle
-- calls background() of every telemetry script, the shown one included, and run() of the shown
-- one. So a cycle is background() alone with the screen closed, background() + run() with it open.
--
-- Four passes, each on a fresh load of the script:
--   count: VM instructions of the script's own code, C calls (Lua library + radio API),
--          loadScript() calls and full garbage collections it asks for
--   alloc: bytes allocated per call (GC stopped; memory freed by the script's own
--          collectgarbage() calls is added back, so this is what it allocated)
--   time:  CPU time per cycle on this Mac, GC running normally (a relative figure only)
--   heap:  heap after load, highest heap reached during the session, live heap after it
-- Prints "key value" lines for the summary, then a readable report.

local NAME, MODE, LUAC, EXT = arg[1], arg[2] or "src", arg[3], arg[4]
local VIEW = tonumber(arg[5] or "0")
local here = (arg[0]:match("^(.*)/") or ".") .. "/"
local ROOT = here .. "../../"
local floor, clock = math.floor, os.clock
local dio, gc = io, collectgarbage        -- the desktop io and GC, before the scripts see mocks

-- ------------------------------------------------------------------ sources
local INAV = EXT .. "/LuaTelemetry/src/"
local SCRIPTS = {
  flight = {path = ROOT .. "flight/SCRIPTS/TELEMETRY/flight.lua"},
  recovr = {path = ROOT .. "recovr/SCRIPTS/TELEMETRY/recovr.lua"},
  inav = {path = INAV .. "iNav.lua"},
  gpsqr = {path = EXT .. "/gpsqr-1.0.0/GPSqrI.lua"},
  gpsqr_master = {path = EXT .. "/edgetx-gps-qrcode/gps_qr_src.lua",
                  patch = function(s) return (s:gsub("local INVERTED = false", "local INVERTED = true")) end},
}
local SC = assert(SCRIPTS[NAME], "unknown script " .. tostring(NAME))

local function readf(p) local f = assert(dio.open(p, "rb")) local s = f:read("*a") f:close() return s end
local function chunk(path, patch)          -- source text, or stripped bytecode (what the radio runs)
  local s = readf(path)
  if patch then s = patch(s) end
  if MODE ~= "strip" then return s end
  local tin, tout = os.tmpname(), os.tmpname()
  local f = dio.open(tin, "wb") f:write(s) f:close()
  assert(os.execute(LUAC .. " -s -o " .. tout .. " " .. tin))
  local b = readf(tout) os.remove(tin) os.remove(tout)
  return b
end
local CHUNKS = {main = chunk(SC.path, SC.patch)}
if NAME == "inav" then                    -- every module iNav.lua can loadScript()
  for _, m in ipairs({"config", "modes", "data", "load", "reset", "other", "crsf", "func_t",
                      "view", "pilot", "radar", "alt", "menu", "save"}) do
    CHUNKS[m] = chunk(INAV .. "iNav/" .. m .. ".lua")
  end
end
local function isScript(src) return src == "=?" or src:sub(1, 3) == "=S:" end  -- stripped or ours

-- ------------------------------------------------------------------ radio mocks
local T = 0
local SENS = {}
local NAMES, IDS = {}, {}
local UNITS = {Alt = 9, GAlt = 9, VSpd = 5, GSpd = 7, Curr = 2, RxBt = 1, ["tx-voltage"] = 1,
               Capa = 3, ["1RSS"] = 0, TPWR = 0}
for i, n in ipairs({"RQly", "Ptch", "Roll", "Yaw", "GSpd", "Alt", "GAlt", "VSpd", "Hdg", "GPS", "Sats",
                    "FM", "Curr", "RxBt", "TPWR", "1RSS", "2RSS", "tx-voltage", "Capa", "RFMD"}) do
  IDS[n] = i; NAMES[i] = n
end
local NC, LOADS, FULLGC, FREED = 0, 0, 0, 0
local CLOCK = {year = 2026, mon = 12, day = 14, hour = 16, min = 24, sec = 0}
function getTime() NC = NC + 1 return T end
function getFieldInfo(n)
  NC = NC + 1
  local i = IDS[n]
  if i then return {id = i, name = n, desc = n, unit = UNITS[n] or 0} end
end
function getDateTime()
  NC = NC + 1
  return {year = CLOCK.year, mon = CLOCK.mon, day = CLOCK.day, hour = CLOCK.hour, min = CLOCK.min, sec = 0}
end
function getGeneralSettings()
  NC = NC + 1
  return {battWarn = 7.0, battMin = 6.599999904632568, battMax = 8.399999618530273, imperial = 0,
          language = "EN", voice = "en", gtimer = 0, timezone = 0, timezoneMinutes = 0}
end
function getVersion() NC = NC + 1 return "2.10.5", "t20v2", 2, 10, 5, "EdgeTX" end
function getValue(id)
  NC = NC + 1
  local v = SENS[type(id) == "string" and id or NAMES[id]]
  if v == nil then return 0 end
  return v
end
function getRSSI()                        -- EdgeTX's link value; 0 once telemetry is lost
  NC = NC + 1
  local q = SENS.RQly
  if q == nil then return 0, 45, 42 end
  return q, 45, 42
end
function getUsage() NC = NC + 1 return 0 end
local function nop() NC = NC + 1 return 0 end
playFile, playNumber, playTone, playHaptic, killEvents = nop, nop, nop, nop, nop
model = {getInfo = function() NC = NC + 1 return {name = "Quad", bitmap = ""} end,
         getTimer = function() NC = NC + 1 return {value = 3600, mode = 0, start = 0} end,
         setTimer = nop}
LCD_W, LCD_H = 128, 64
SMLSIZE, MIDSIZE, DBLSIZE, XXLSIZE = 0x200, 0x300, 0x400, 0x500  -- no TINSIZE on B&W
INVERS, RIGHT, BOLD, FORCE, ERASE, DOTTED, SOLID, BLINK = 2, 4, 0x40, 2, 4, 0x55, 0xFF, 1
GREY_DEFAULT, PREC1, PREC2, LEFT = 0, 0x10, 0x20, 0
PLAY_NOW, PLAY_BACKGROUND = 0, 1
EVT_ENTER_BREAK, EVT_EXIT_BREAK, EVT_MENU_BREAK, EVT_UP_FIRST, EVT_DOWN_FIRST = 98, 97, 96, 0x64, 0x65
EVT_PLUS_FIRST, EVT_MINUS_FIRST, EVT_ROT_LEFT, EVT_ROT_RIGHT = 0x66, 0x67, 0x68, 0x69
EVT_UP_REPT, EVT_DOWN_REPT, EVT_PLUS_REPT, EVT_MINUS_REPT = 0x6a, 0x6b, 0x6c, 0x6d
lcd = setmetatable({}, {__index = function() return nop end})   -- every lcd.* is one C call
local FILES = {}
io = {
  open = function(n, m)
    NC = NC + 1
    if m == nil or m:sub(1, 1) == "r" then if not FILES[n] then return nil end return {n = n, s = FILES[n], p = 1} end
    FILES[n] = "" return {n = n}
  end,
  read = function(f, len) NC = NC + 1 local s = f.s:sub(f.p, f.p + len - 1) f.p = f.p + len return s end,
  write = function(f, s) NC = NC + 1 FILES[f.n] = FILES[f.n] .. s end,
  close = function() NC = NC + 1 end,
}
if not bit32 then bit32 = {bxor = load("return function(a, b) return a ~ b end")()} end
function collectgarbage(opt, ...)         -- the scripts' own calls: counted, and what they free noted
  NC = NC + 1
  if opt == nil or opt == "collect" then
    FULLGC = FULLGC + 1
    local before = gc("count")
    gc("collect")
    FREED = FREED + (before - gc("count"))
    return 0
  end
  return gc(opt, ...)
end
function loadScript(path, env)            -- iNav's modules: "/SCRIPTS/TELEMETRY/iNav/<m>.luac"
  NC = NC + 1; LOADS = LOADS + 1
  local m = path:match("([%w_]+)%.luac$") or path:match("([%w_]+)$")
  local c = assert(CHUNKS[m], "no module " .. path)
  local f = assert(load(c, "=S:" .. m, MODE == "strip" and "b" or "t"))
  if m == "config" and VIEW ~= 0 then     -- the user's choice of view, as the menu would save it
    return function(...) local cfg = f(...) cfg[25].v = VIEW return cfg end
  end
  return f
end

-- ------------------------------------------------------------------ the script under test
local S
local function loadMain()
  local f = assert(load(CHUNKS.main, "=S:" .. NAME, MODE == "strip" and "b" or "t"))
  S = f()
  if S.init then S.init() end
end

-- ------------------------------------------------------------------ the session
local PASS                                -- "count" | "alloc" | "time" | "heap"
local getinfo = debug.getinfo
local INS, CC = 0, 0
local function hookCount(ev)
  if ev == "count" then
    if isScript(getinfo(2, "S").source) then INS = INS + 1 end
  elseif getinfo(2, "S").what == "C" then
    local c = getinfo(3, "S")
    if c and isScript(c.source) then CC = CC + 1 end
  end
end
local PEAK = 0
local function hookHeap() local k = gc("count") if k > PEAK then PEAK = k end end

local R                                   -- results of this pass
local function newStats() return {i = 0, c = 0, l = 0, g = 0, a = 0, t = 0, isum = 0, csum = 0,
                                          asum = 0, tsum = 0, lsum = 0, gsum = 0, n = 0} end
local ERR
local function call(kind, ev)             -- one run() or background(); returns its costs
  local fn = kind == "run" and S.run or S.background
  if not fn then return 0, 0, 0, 0, 0, 0 end
  INS, CC = 0, 0
  local n0, l0, g0, f0 = NC, LOADS, FULLGC, FREED
  local ok, e, m0, t0
  if PASS == "count" then
    debug.sethook(hookCount, "c", 1)
    ok, e = pcall(fn, ev)
    debug.sethook()
  elseif PASS == "alloc" then
    gc("stop"); m0 = gc("count")
    ok, e = pcall(fn, ev)
    m0 = (gc("count") - m0 + FREED - f0) * 1024
    gc("restart")
  elseif PASS == "time" then
    t0 = clock()
    ok, e = pcall(fn, ev)
    t0 = (clock() - t0) * 1e6
  else
    debug.sethook(hookHeap, "", 100)
    ok, e = pcall(fn, ev)
    debug.sethook()
    hookHeap()
  end
  if not ok then ERR = ERR or string.format("%s() at t=%.1f s: %s", kind, T / 100, tostring(e)) end
  return INS, CC + NC - n0, LOADS - l0, FULLGC - g0, m0 or 0, t0 or 0
end
local function add(st, i, c, l, g, a, t)
  if i > st.i then st.i, st.ti = i, T end
  if c > st.c then st.c = c end
  if l > st.l then st.l = l end
  if g > st.g then st.g = g end
  if a > st.a then st.a = a end
  if t > st.t then st.t = t end
  st.isum, st.csum, st.lsum, st.gsum = st.isum + i, st.csum + c, st.lsum + l, st.gsum + g
  st.asum, st.tsum, st.n = st.asum + a, st.tsum + t, st.n + 1
end

local SHOWN = true
local LIVE = 0
local function cycle()                    -- one 50 ms cycle
  T = T + 5
  if PASS == "heap" then                  -- start from live data only: the peak is then the live
    gc("collect")                         -- heap plus what this cycle allocates before EdgeTX's GC
    local k = gc("count") if k > LIVE then LIVE = k end
  end
  local i, c, l, g, a, t = call("bg")
  add(R.bg, i, c, l, g, a, t)
  if SHOWN then
    local i2, c2, l2, g2, a2, t2 = call("run", 0)
    add(R.run, i2, c2, l2, g2, a2, t2)
    i, c, l, g, a, t = i + i2, c + c2, l + l2, g + g2, a + a2, t + t2
    add(R.open, i, c, l, g, a, t)
  else
    add(R.closed, i, c, l, g, a, t)
  end
end
local function secs(s) for _ = 1, floor(s * 20 + 0.5) do cycle() end end

local HLA, HLO, R2D = 45.50731, -73.55912, 57.29578
local function quad(t, dist, brg, alt)    -- ELRS sensors of a quad in flight at t (s)
  local b = brg / R2D
  SENS.GPS = {lat = HLA + dist * math.cos(b) / 111195,
              lon = HLO + dist * math.sin(b) / (111195 * math.cos(HLA / R2D))}
  SENS.GAlt, SENS.Alt = 300 + alt, alt
  SENS.Ptch = math.sin(t * 0.7) * 0.6 - 0.4
  SENS.Roll = math.sin(t * 0.43) * 1.2
  SENS.Yaw = (t * 0.1) % 6.28 - 3.14
  SENS.GSpd, SENS.VSpd, SENS.Hdg = 80 + 40 * math.sin(t * 0.1), math.sin(t * 0.3) * 4, (brg + 180) % 360
  SENS.Curr, SENS.RxBt, SENS.Capa = 40 + 20 * math.sin(t), 22.8 - t / 600, 3 + floor(t * 10)
  SENS.FM = floor(t / 20) % 3 == 2 and "ANGL" or "AIR"
  SENS.RQly = 100 - floor(t / 30) % 40
  SENS["1RSS"], SENS["2RSS"] = -60 - floor(t / 20) % 40, -62 - floor(t / 25) % 40
  SENS.Sats, SENS.TPWR, SENS.RFMD = 14, 250, 7
end
local function lose() for k in pairs(SENS) do SENS[k] = nil end SENS["tx-voltage"] = 7.9 end

local function session()
  R = {run = newStats(), bg = newStats(), open = newStats(), closed = newStats()}
  for k in pairs(FILES) do FILES[k] = nil end
  lose()
  T = T + 100000
  SHOWN = true; secs(5)                                          -- radio on, no quad
  SENS.RQly, SENS.TPWR, SENS["1RSS"], SENS["2RSS"], SENS.RxBt = 100, 100, -40, -42, 25.1
  SENS.Sats, SENS.GPS, SENS.FM, SENS.GAlt, SENS.Alt, SENS.RFMD = 3, {lat = 0, lon = 0}, "AIR*", 0, 0, 7
  SENS.Ptch, SENS.Roll, SENS.Yaw, SENS.Hdg, SENS.Capa = 0, 0, 0, 0, 0
  secs(20)                                                       -- linked, no fix
  SENS.Sats, SENS.GPS, SENS.GAlt = 11, {lat = HLA, lon = HLO}, 300
  secs(30)                                                       -- fix on the bench
  SENS.FM = "AIR"                                                -- armed
  local t0 = T
  for k = 1, 20 * 600 do                                         -- 10 min out to 12 km and back
    local t = (T - t0) / 100
    local d = t < 300 and t * 40 or (600 - t) * 40
    quad(t, d, 140, 50 + d / 20)
    SHOWN = k <= 6000                                            -- screen open on the way out,
    cycle()                                                      -- closed on the way back
  end
  SENS.FM = "AIR*"; SHOWN = true; secs(10)                       -- crash, disarmed, still linked
  lose(); secs(120)                                              -- link lost: walk to the quad
  for p = -90, 90, 10 do                                         -- attitude sweep, screen open
    for r = -180, 180, 10 do
      quad(0, 12640, (p * 13) % 360, 1250)
      SENS.Ptch, SENS.Roll, SENS.VSpd = -p / R2D, r / R2D, (r % 21) - 10
      secs(0.2)
    end
  end
end

-- ------------------------------------------------------------------ passes
local out = {}
local function put(k, v) out[#out + 1] = string.format("%s %s", k, v) end

-- heap after load: the script, its upvalues and the tables it built at load
for _ = 1, 4 do gc("collect") end
local h0 = gc("count")
loadMain()
for _ = 1, 4 do gc("collect") end
put("heap_load_kb", string.format("%.1f", gc("count") - h0))

for _, p in ipairs({"count", "alloc", "time", "heap"}) do
  PASS = p
  if p ~= "count" then S = nil; for _ = 1, 4 do gc("collect") end; h0 = gc("count"); loadMain() end
  PEAK, LIVE = gc("count"), 0
  session()
  for _, k in ipairs({"run", "bg", "open", "closed"}) do
    local st = R[k]
    if p == "count" then
      put(k .. "_worst_instr", st.i); put(k .. "_worst_ccalls", st.c)
      put(k .. "_mean_instr", string.format("%.1f", st.isum / math.max(st.n, 1)))
      put(k .. "_mean_ccalls", string.format("%.1f", st.csum / math.max(st.n, 1)))
      put(k .. "_loadscript_per_call", string.format("%.3f", st.lsum / math.max(st.n, 1)))
      put(k .. "_fullgc_per_call", string.format("%.3f", st.gsum / math.max(st.n, 1)))
      put(k .. "_n", st.n)
    elseif p == "alloc" then
      put(k .. "_worst_alloc_b", string.format("%.0f", st.a))
      put(k .. "_mean_alloc_b", string.format("%.1f", st.asum / math.max(st.n, 1)))
    elseif p == "time" then
      put(k .. "_worst_us", string.format("%.0f", st.t))
      put(k .. "_mean_us", string.format("%.2f", st.tsum / math.max(st.n, 1)))
    end
  end
  if p == "heap" then
    put("heap_peak_kb", string.format("%.1f", PEAK - h0))
    put("heap_live_max_kb", string.format("%.1f", LIVE - h0))
    for _ = 1, 4 do gc("collect") end
    put("heap_after_kb", string.format("%.1f", gc("count") - h0))
  end
end
put("error", ERR and ("%q"):format(ERR) or "none")
print(table.concat(out, "\n"))
