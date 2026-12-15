-- bench.lua: run the real generated script under a desktop Lua with EdgeTX mocks.
--   lua5.2 bench.lua ../SCRIPTS/TELEMETRY/recovr.lua      (EdgeTX 2.9 / 2.10)
--   lua5.3 bench.lua ../SCRIPTS/TELEMETRY/recovr.lua      (EdgeTX 2.11+)
-- 1. encoder vs golden.txt (reference matrices from tools/qrv3.py)
-- 2. VM instructions, C calls and allocation of every run()/background() call
--    through a whole flight: boot, no fix, home, flight, crash, link loss, new quad.
-- EdgeTX yields a script after 50 ms; this prints the worst call so it can be
-- compared with that budget (F407 @168 MHz: roughly 3-6 M VM instructions/s).
-- Instruction counts are the script's own (mock code excluded). Run again with a
-- second argument "alloc" for allocation figures (the counting hook allocates).

local script = arg[1] or "../SCRIPTS/TELEMETRY/recovr.lua"
local ALLOC = arg[2] == "alloc"  -- second pass: no hook (the hook itself allocates), bytes only
local here = (arg[0]:match("^(.*)/") or ".") .. "/"

local lines = io.lines        -- the desktop io, before it is replaced by the radio's

-- ------------------------------------------------------------------ mocks
local T = 0
local SENS = {}              -- name -> value; GPS = {lat=, lon=} or 0 when no link
local IDS = {GPS = 1, GAlt = 2, Sats = 3, FM = 4, RQly = 5}
local NAMES = {"GPS", "GAlt", "Sats", "FM", "RQly"}
local NC = 0                 -- C calls into the mocked API
local FILES = {}

function getTime() NC = NC + 1 return T end
function getFieldInfo(n) NC = NC + 1 local i = IDS[n] return i and {id = i, name = n} end
function getDateTime() NC = NC + 1 return {year = 2026, mon = 12, day = 14, hour = 14, min = 32, sec = 0} end
function getValue(id) NC = NC + 1 local v = SENS[NAMES[id]] if v == nil then return 0 end return v end
SMLSIZE, MIDSIZE, DBLSIZE = 0x200, 0x300, 0x400   -- no TINSIZE: B&W EdgeTX does not export it
INVERS, RIGHT, BOLD, FORCE, ERASE, DOTTED, SOLID = 2, 4, 0x40, 2, 4, 0x55, 0xFF
lcd = {
  clear = function() NC = NC + 1 end,
  drawText = function(x, y, s, f) NC = NC + 1 assert(type(s) == "string" or type(s) == "number") end,
  drawLine = function() NC = NC + 1 end,
  drawFilledRectangle = function(x, y, w, h, f)
    NC = NC + 1
    assert(math.floor(x) == x and math.floor(y) == y and math.floor(w) == w and math.floor(h) == h)
  end,
}
local fh = {}
io = {
  open = function(n, m)
    NC = NC + 1
    if m == "r" then if not FILES[n] then return nil end return {n = n, s = FILES[n]} end
    FILES[n] = "" return {n = n}
  end,
  read = function(f, len) return f.s:sub(1, len) end,
  write = function(f, s) FILES[f.n] = FILES[f.n] .. s end,
  close = function() end,
}
if not bit32 then  -- Lua 5.3 built without LUA_COMPAT_5_2
  bit32 = {bxor = load("return function(a, b) return a ~ b end")()}
end

-- ------------------------------------------------------------------ helpers
local function upval(f, name, seen)
  seen = seen or {}
  if seen[f] then return end
  seen[f] = true
  local i = 1
  while true do
    local n, v = debug.getupvalue(f, i)
    if not n then return end
    if n == name then return v end
    if type(v) == "function" then
      local r = upval(v, name, seen)
      if r ~= nil then return r end
    end
    i = i + 1
  end
end

local INS = 0
local SRC = "@" .. script
local getinfo = debug.getinfo
local CC = 0                              -- calls the script makes into C (string.*, math.*, ...)
local function count(ev)                  -- only the script's own work, not the mocks'
  if ev == "count" then
    if getinfo(2, "S").source == SRC then INS = INS + 1 end
  elseif getinfo(2, "S").what == "C" and getinfo(3, "S").source == SRC then
    CC = CC + 1
  end
end
local function measure(fn, ...)
  collectgarbage("collect")
  collectgarbage("stop")
  local m0, n0 = collectgarbage("count"), NC
  INS, CC = 0, 0
  if ALLOC then fn(...) else
    debug.sethook(count, "c", 1)
    fn(...)
    debug.sethook()
  end
  local alloc = (collectgarbage("count") - m0) * 1024
  collectgarbage("restart")
  return INS, CC + NC - n0, alloc       -- the mocked radio API is C on the radio
end

collectgarbage("collect")
local H0 = collectgarbage("count")
local S = assert(loadfile(script))()
if S.init then S.init() end
collectgarbage("collect")
local HS = collectgarbage("count") - H0
local run, bg = S.run, S.background
local encA, encR, encB, encC = upval(run, "encA"), upval(run, "encR"), upval(run, "encB"), upval(run, "encC")
assert(encA and encR and encB and encC, "encoder functions not found")
local function encA1(c) encA(c) encR(2, 13) end   -- the frames run() gives them
local function encA2() encR(14, 25) end

-- ------------------------------------------------------------------ 1. golden
local ok, tot = 0, 0
local mx = {A = 0, R = 0, B = 0, C = 0}
local mc = {A = 0, R = 0, B = 0, C = 0}
for ln in lines(here .. "golden.txt") do
  local url, rows = ln:match("^(%S+)\t(.*)$")
  local ia, ca = measure(encA1, url:match(",") and url:match("=(.*)$"))  -- the script encodes "lat,lon"; the URL is baked in
  local ir, cr = measure(encA2)
  mx.R, mc.R = math.max(mx.R, ir), math.max(mc.R, cr)
  local ib, cb = measure(encB)
  local ic, cc = measure(encC, 0, 112)
  local ic2, cc2 = measure(encC, 120, 224)
  ic, cc = math.max(ic, ic2), math.max(cc, cc2)
  mx.A, mx.B, mx.C = math.max(mx.A, ia), math.max(mx.B, ib), math.max(mx.C, ic)
  mc.A, mc.B, mc.C = math.max(mc.A, ca), math.max(mc.B, cb), math.max(mc.C, cc)
  local Q, nQ = upval(encC, "Q"), upval(encC, "nQ")
  local m = {}
  for i = 1, nQ do
    local v = Q[i]
    local x = v % 64; v = (v - x) / 64
    local y = v % 64; v = (v - y) / 64
    local w = v % 64
    local h = (v - w) / 64
    for r = y / 2, (y + h) / 2 - 1 do
      for c = x / 2, (x + w) / 2 - 1 do m[r * 29 + c] = 1 end
    end
  end
  local good, r = true, 0
  for word in rows:gmatch("%x+") do      -- one hex digit at a time: no float32 rounding
    for c = 0, 28 do
      local d = tonumber(word:sub(8 - (c - c % 4) / 4, 8 - (c - c % 4) / 4), 16)
      local want = math.floor(d / 2 ^ (c % 4)) % 2 == 1
      if want ~= (m[r * 29 + c] == 1) then good = false end
    end
    r = r + 1
  end
  tot = tot + 1
  if good then ok = ok + 1 else print("MISMATCH " .. url) end
end
print(string.format("encoder vs golden: %d/%d   worst VM instructions / C calls: encA+R1 %d/%d  R2 %d/%d  encB %d/%d  encC (each half) %d/%d",
  ok, tot, mx.A, mc.A, mx.R, mc.R, mx.B, mc.B, mx.C, mc.C))

-- ------------------------------------------------------------------ 2. flight
local worst = {run = {0}, bg = {0}}
local function step(screen, ev)
  local i, c, a
  if screen then i, c, a = measure(run, ev or 0) else i, c, a = measure(bg) end
  local w = worst[screen and "run" or "bg"]
  if (ALLOC and a or i) > (ALLOC and (w[3] or -1) or w[1]) then w[1], w[2], w[3], w[4] = i, c, a, T end
end
local function tick(n, screen) for _ = 1, n do T = T + 5; step(screen) end end  -- 50 ms cycle

local H = {lat = 45.50170, lon = -73.56730}
SENS.GPS = 0
tick(200, true)                                         -- radio on, no model
SENS.GPS, SENS.Sats, SENS.GAlt, SENS.FM = {lat = 0, lon = 0}, 3, 0, "WAIT*"; SENS.RQly = 100
tick(200, true)                                         -- link, no fix
SENS.GPS, SENS.Sats, SENS.GAlt, SENS.FM = {lat = H.lat, lon = H.lon}, 9, 12, "ACRO*"
tick(400, true)                                         -- fix at the field
SENS.FM = "ACRO"
for k = 1, 3600 do                                      -- 3 min flight, screen closed
  SENS.GPS = {lat = H.lat + k * 1.6e-6, lon = H.lon + k * 2.3e-6}
  SENS.GAlt = 12 + (k % 600) / 10
  T = T + 5; step(false)
end
for k = 1, 400 do                                       -- open the screen in flight
  SENS.GPS = {lat = H.lat + (3600 + k) * 1.6e-6, lon = H.lon + (3600 + k) * 2.3e-6}
  T = T + 5; step(true)
end
SENS.FM = "!FS!"; tick(100, true)
SENS.FM = "ACRO*"; tick(100, true)                      -- crashed, disarmed, still linked
SENS.GPS, SENS.Sats, SENS.FM, SENS.GAlt, SENS.RQly = 0, 0, 0, 0, 0     -- battery ejected
tick(2000, true)
for k = 1, 50 do T = T + 5; step(true, 100 + k % 3) end  -- key presses
if ALLOC then
  print(string.format("garbage per call, worst: run() %.0f B   background() %.0f B",
    worst.run[3], worst.bg[3]))
else
  print(string.format("run(): worst %d VM instructions, %d C calls (t=%d)",
    worst.run[1], worst.run[2], worst.run[4]))
  print(string.format("background(): worst %d VM instructions, %d C calls",
    worst.bg[1], worst.bg[2]))
end
collectgarbage("collect")
print(string.format("script heap: %.1f KB after load + init", HS))

-- ------------------------------------------------------------------ 3. new quad
local F0 = FILES["/SCRIPTS/TELEMETRY/recovr.dat"]
SENS.GPS, SENS.Sats, SENS.GAlt, SENS.FM = {lat = 0, lon = 0}, 2, 0, "WAIT*"  -- plugged in, no fix
for _ = 1, 20 do T = T + 5; S.run(0) end
local good = F0 ~= nil and upval(S.run, "LA") == nil                         -- old crash wiped
  and FILES["/SCRIPTS/TELEMETRY/recovr.dat"] == F0                            -- file kept
SENS.GPS, SENS.Sats = {lat = H.lat + 0.001, lon = H.lon}, 9                   -- first fix
for _ = 1, 20 do T = T + 5; S.run(0) end
good = good and upval(S.run, "LA") ~= nil and FILES["/SCRIPTS/TELEMETRY/recovr.dat"] ~= F0
collectgarbage("collect")
print(string.format("Lua heap now %.1f KB (script + data)", collectgarbage("count")))
print("new quad: wiped at link, file replaced at its first fix: " .. (good and "OK" or "FAIL"))
os.exit((ok == tot and good) and 0 or 1)
