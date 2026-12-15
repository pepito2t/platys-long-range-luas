-- test.lua: run the real preflt.lua under a desktop Lua with EdgeTX mocks.
--   lua5.2    test.lua ../SCRIPTS/TELEMETRY/preflt.lua frames.txt   (EdgeTX 2.9 / 2.10)
--   lua5.3-32 test.lua ../SCRIPTS/TELEMETRY/preflt.lua frames.txt   (EdgeTX 2.11+)
-- 1. scenario: boot, link, bench, flight, loss, hours later, another quad. Every lcd
--    call of every frame goes to frames.txt (check.py renders and checks them).
-- 2. cost: VM instructions, C calls of every run()/background() call; worst printed.
-- 3. garbage per call (second pass, no hook) and heap.
-- 4. fuzz: random sensor values, missing sensors, time jumps: no error, every lcd
--    argument an integer, every string within the screen's character set.
-- Exit code 0 only if every check passed.

local script, out = arg[1] or "../SCRIPTS/TELEMETRY/preflt.lua", arg[2] or "frames.txt"
local FAIL = 0
local CHECK = true
local function fail(m) if not CHECK then return end FAIL = FAIL + 1 print("FAIL " .. m) end

-- ------------------------------------------------------------------ mocks
local T = 0
local SENS = {}                 -- name -> value; missing name: sensor not discovered
local HIDE = {}                 -- name -> true: getFieldInfo does not know it
local IDS = {RQly = 1, Sats = 2, GPS = 3, RxBt = 4, TPWR = 5, ["1RSS"] = 6, ["2RSS"] = 7,
             ["tx-voltage"] = 8, FM = 9}
local NAMES = {}
for k, v in pairs(IDS) do NAMES[v] = k end
local NC, TXV = 0, 7.9
local CLOCK = {year = 2026, mon = 12, day = 14, hour = 16, min = 24, sec = 0}
local ALLOC = false
local REC                       -- current frame's calls, or nil

function getTime() NC = NC + 1 return T end
function getFieldInfo(n) NC = NC + 1 local i = IDS[n] if i and not HIDE[n] then return {id = i, name = n} end end
function getDateTime() NC = NC + 1 return CLOCK end
-- Radio Setup battery range as the radio gives it: float32 volts (6.6 reads 6.5999999)
local GS0 = {battMin = 6.599999904632568, battMax = 8.399999618530273, battWarn = 7.0}
local GS = GS0
function getGeneralSettings()         -- a new table every call, like the radio
  NC = NC + 1
  if type(GS) ~= "table" then return GS end
  local r = {language = "EN", voice = "en", imperial = 0, gtimer = 0}
  for k, v in pairs(GS) do r[k] = v end
  return r
end
function getValue(id)
  NC = NC + 1
  local n = type(id) == "string" and id or NAMES[id]
  if n == "tx-voltage" then return TXV end
  local v = SENS[n]
  if v == nil then return 0 end
  return v
end
SMLSIZE, MIDSIZE, DBLSIZE = 0x200, 0x300, 0x400   -- no TINSIZE: B&W EdgeTX does not export it
INVERS, RIGHT, BOLD, FORCE, ERASE, DOTTED, SOLID = 2, 4, 0x40, 2, 4, 0x55, 0xFF
local floor = math.floor
local function int(...)          -- what luaL_checkinteger accepts under LUA_32BITS too
  for i = 1, select("#", ...) do
    local v = select(i, ...)
    if type(v) ~= "number" or floor(v) ~= v or v < -32768 or v > 32767 then
      error("lcd argument " .. i .. " not an integer: " .. tostring(v), 3)
    end
  end
end
local function rec(s) if REC and not ALLOC then REC[#REC + 1] = s end end
lcd = {
  clear = function() NC = NC + 1 rec("C") end,
  drawText = function(x, y, s, f)
    NC = NC + 1
    if ALLOC then return end            -- the checks below allocate: not the script's garbage
    int(x, y, f)
    if type(s) ~= "string" or s:find("[^ -~]") then error("bad text " .. tostring(s), 2) end
    rec(string.format("T\t%d\t%d\t%s\t%d", x, y, s, f))
  end,
  drawLine = function(a, b, c, d, p, f) NC = NC + 1 if ALLOC then return end int(a, b, c, d, p, f)
    rec(string.format("L\t%d\t%d\t%d\t%d\t%d\t%d", a, b, c, d, p, f)) end,
  drawFilledRectangle = function(x, y, w, h, f) NC = NC + 1 if ALLOC then return end int(x, y, w, h, f)
    rec(string.format("F\t%d\t%d\t%d\t%d\t%d", x, y, w, h, f)) end,
  drawRectangle = function(x, y, w, h, f) NC = NC + 1 if ALLOC then return end int(x, y, w, h, f)
    rec(string.format("R\t%d\t%d\t%d\t%d\t%d", x, y, w, h, f)) end,
}

-- ------------------------------------------------------------------ cost
local SRC, getinfo = "@" .. script, debug.getinfo
local INS, CC = 0, 0
local function count(ev)
  if ev == "count" then
    if getinfo(2, "S").source == SRC then INS = INS + 1 end
  elseif getinfo(2, "S").what == "C" and getinfo(3, "S").source == SRC then
    CC = CC + 1
  end
end
local function measure(fn, ...)
  if not ALLOC then collectgarbage("collect") end  -- ALLOC: the collector stays stopped for the
  collectgarbage("stop")                           -- whole pass (a full collection per call shrinks
                                                   -- the string table, which then regrows: noise)
  local m0, n0 = collectgarbage("count"), NC
  INS, CC = 0, 0
  if ALLOC then fn(...) else
    debug.sethook(count, "c", 1)
    fn(...)
    debug.sethook()
  end
  local a = (collectgarbage("count") - m0) * 1024
  if not ALLOC then collectgarbage("restart") end
  return INS, CC + NC - n0, a
end

-- ------------------------------------------------------------------ scenario
local fh = assert(io.open(out, "w"))
local S, run, bg
local worst
local TLOAD = 0
local function load()
  TLOAD = T
  collectgarbage("collect")
  local h0 = collectgarbage("count")
  S = assert(loadfile(script))()
  S.init()
  collectgarbage("collect")
  run, bg = S.run, S.background
  return collectgarbage("count") - h0
end
local LAST                       -- calls of the last frame drawn
local function step(screen, ev)
  local i, c, a
  if screen then
    REC = {}
    i, c, a = measure(run, ev or 0)
    if #REC > 0 then LAST = REC end
    REC = nil
  else
    i, c, a = measure(bg)
  end
  local w = worst[screen and "run" or "bg"]
  if i > w.i then w.i, w.ti = i, T end
  if c > w.c then w.c = c end
  if a > w.a then w.a, w.ta = a, T end
  if T - TLOAD > 300 and a > (w.s or 0) then w.s = a end
  w.sum, w.n = (w.sum or 0) + a, (w.n or 0) + 1
end
local function tick(sec, screen) for _ = 1, floor(sec * 20 + 0.5) do T = T + 5; step(screen) end end
local function flag()
  for _, s in ipairs(LAST) do
    local x, y, t = s:match("^T\t(%d+)\t(%d+)\t([^\t]*)")
    if y == "1" and (x == "0" or x == "1") then return t end
  end
end
local function frame(name)        -- the last frame drawn, under a name
  fh:write("FRAME\t" .. name .. "\n")
  for _, s in ipairs(LAST) do fh:write(s, "\n") end
end
local function until_flag(want, max)    -- tick (screen on) until the flag reads want
  for _ = 1, max * 20 do
    T = T + 5; step(true)
    if flag() == want then return true end
  end
  fail("flag never read " .. want .. " (last " .. tostring(flag()) .. ")")
end
local function link(on, v)
  for k in pairs(SENS) do SENS[k] = nil end
  if on then for k, x in pairs(v) do SENS[k] = x end end
end

local BASE = {RQly = 100, Sats = 14, GPS = {lat = 45.50731, lon = -73.55912}, RxBt = 16.6,
              TPWR = 250, ["1RSS"] = -38, ["2RSS"] = -41, FM = "AIR*"}
local function right()            -- the text at the top right (flight mode)
  for _, s in ipairs(LAST) do
    local x, y, t = s:match("^T\t(%d+)\t(%d+)\t([^\t]*)")
    if y == "1" and x == "127" then return t end
  end
end
local function has(c)               -- a call of the last frame drawn
  for _, s in ipairs(LAST) do if s == c then return true end end
end
local function batbar()            -- the calls of the TX bar (x 45..82, y 61..63)
  local r = {}
  for _, s in ipairs(LAST) do
    local k, x, y = s:match("^([RF])\t(%d+)\t(%d+)")
    if k and tonumber(x) >= 45 and tonumber(x) <= 82 and tonumber(y) >= 61 then r[#r + 1] = s end
  end
  return table.concat(r, " | ")
end
local function copy(t, o) local r = {} for k, v in pairs(t) do r[k] = v end
  for k, v in pairs(o or {}) do r[k] = v end return r end

local function scenario()
  worst = {run = {i = 0, c = 0, a = 0}, bg = {i = 0, c = 0, a = 0}}
  T = 0; TXV = 7.9; GS = GS0
  local heap = load()
  link(false)
  tick(3, true)
  if flag() ~= "NO DATA" then fail("boot flag " .. tostring(flag())) end
  frame("No telemetry yet")
  link(true, BASE); tick(2, true)
  if flag() ~= "LQ 100" then fail("live flag " .. tostring(flag())) end
  if right() ~= "AIR*" then fail("flight mode " .. tostring(right())) end
  frame("Live")
  -- TX 7.9 V on 6.6..8.4 V, warning 7.0 V: 26 of 36 px, the gap at x 54
  if not has("T\t48\t54\tTX 7.9 V\t512") then fail("TX text not on the 2nd RSSI row") end
  local want = "R\t45\t61\t9\t3\t2 | R\t55\t61\t28\t3\t2 | F\t46\t62\t8\t1\t2 | F\t55\t62\t17\t1\t2"
  if batbar() ~= want then fail("TX bar at 7.9 V: " .. batbar()) end
  tick(1, false); tick(1, true)          -- screen closed and reopened, every value present
  if batbar() ~= want then fail("TX bar after reopening: " .. batbar()) end
  link(true, copy(BASE, {Sats = 5, RxBt = 14.9, TPWR = 10, ["2RSS"] = -71})); TXV = 6.8
  tick(2, true)
  frame("Live, bench oddities")
  if batbar() ~= "R\t45\t61\t9\t3\t2 | R\t55\t61\t28\t3\t2 | F\t46\t62\t4\t1\t2" then
    fail("TX bar at 6.8 V: " .. batbar()) end
  TXV = 7.9; link(true, BASE); tick(2, true)
  link(false)
  until_flag("LOST 12s", 20); frame("Lost 12 s")
  if right() ~= "AIR*" then fail("flight mode not held " .. tostring(right())) end
  until_flag("LOST 2m05s", 200); frame("Lost 2 min")
  -- a whole flight with the screen on another page
  link(true, copy(BASE, {Sats = 3, GPS = {lat = 0, lon = 0}})); tick(2, true)
  frame("Live, no fix yet")
  for k = 1, 3600 do
    SENS.GPS = {lat = 45.5 + k * 1e-5, lon = -73.5 - k * 1e-5}
    SENS["1RSS"], SENS["2RSS"], SENS.RQly = -40 - k % 50, -45 - k % 40, 100 - k % 30
    T = T + 5; step(false)
  end
  link(false)
  for _ = 1, 3 * 3600 * 20 do T = T + 5; step(false) end    -- 3 h, screen closed
  tick(1.5, true); frame("Lost 3 h, screen opened")
  if flag() ~= "LOST 3h00m" and flag() ~= "LOST 3h01m" then fail("3 h flag " .. tostring(flag())) end
  -- another quad without GPS and with one antenna: nothing of the first may show
  link(true, {RQly = 87, RxBt = 8.1, TPWR = 25, ["1RSS"] = -60}); tick(2, true)
  frame("Live, another quad (no GPS, one antenna)")
  if right() ~= "--" then fail("old quad flight mode shown: " .. tostring(right())) end
  link(true, {RQly = 87, RxBt = 8.1, TPWR = 25, ["1RSS"] = -60, FM = "MODENAMETOOLONG"}); tick(1, true)
  if right() ~= "MODENAMET" then fail("long flight mode " .. tostring(right())) end
  link(true, {RQly = 87, RxBt = 8.1, TPWR = 25, ["1RSS"] = -60, FM = "!FS!"}); tick(1, true)
  if right() ~= "!FS!" then fail("flight mode change " .. tostring(right())) end
  for _, s in ipairs(LAST) do
    local t = s:match("^T\t%d+\t%d+\t([^\t]*)") or ""
    if t:find("45%.") or t:find("73%.") or t == "14" then fail("old quad value shown: " .. s) end
  end
  -- radio settings: read when the screen opens, not while it is shown
  TXV = 7.9
  GS = {battMin = 9.0, battMax = 12.6, battWarn = 9.9}; tick(1, true)
  if not has("R\t45\t61\t9\t3\t2") then fail("settings changed while shown: " .. batbar()) end
  tick(1, false); tick(1, true)
  if batbar() ~= "R\t45\t61\t10\t3\t2 | R\t56\t61\t27\t3\t2" then
    fail("settings not re-read on reopen: " .. batbar()) end
  for _, c in ipairs({                                  -- settings -> bar at 7.9 V
      {{battMin = 6.6, battMax = 8.4, battWarn = 5.0}, "R\t45\t61\t38\t3\t2 | F\t46\t62\t26\t1\t2"},
      {{battMin = 6.6, battMax = 8.4}, "R\t45\t61\t38\t3\t2 | F\t46\t62\t26\t1\t2"},
      {{battMin = 6.6, battMax = 7.6, battWarn = 7.0}, 
        "R\t45\t61\t15\t3\t2 | R\t61\t61\t22\t3\t2 | F\t46\t62\t14\t1\t2 | F\t61\t62\t21\t1\t2"},
      {{battMin = 8.4, battMax = 6.6, battWarn = 7.0}, ""},
      {{battMin = 6.6, battMax = 6.6}, ""},
      {{battMax = 8.4}, ""},
      {nil, ""},
      {{battMin = 0 / 0, battMax = 8.4}, ""}}) do
    GS = c[1]; tick(1, false); tick(1, true)
    if batbar() ~= c[2] then fail("TX bar for settings case " .. _ .. ": " .. batbar()) end
    if not has("T\t48\t54\tTX 7.9 V\t512") then fail("TX text missing, case " .. _) end
  end
  GS = GS0
  local gs = getGeneralSettings; getGeneralSettings = nil     -- an EdgeTX without it
  load(); tick(1, true)
  if batbar() ~= "" or not has("T\t48\t54\tTX 7.9 V\t512") then fail("no getGeneralSettings: " .. batbar()) end
  getGeneralSettings = gs
  -- sensors not discovered yet when the link comes up
  T = T + 100000; HIDE = {RQly = true}; load(); link(true, BASE); tick(1, true)
  if flag() ~= "NO DATA" then fail("undiscovered RQly flag " .. tostring(flag())) end
  HIDE = {}; tick(3, true)
  if flag() ~= "LQ 100" then fail("flag after discovery " .. tostring(flag())) end
  return heap
end

local heap = scenario()
fh:close()
print(string.format("run(): worst %d VM instructions, %d C calls (t=%d)", worst.run.i, worst.run.c, worst.run.ti))
print(string.format("background(): worst %d VM instructions, %d C calls", worst.bg.i, worst.bg.c))
ALLOC, CHECK = true, false
local fh0 = fh
fh = {write = function() end, close = function() end}
scenario()
print(string.format("garbage per call, worst: run() %.0f B (first call after load), %.0f B after; background() %.0f B",
  worst.run.a, worst.run.s or 0, worst.bg.s or 0))
print(string.format("garbage per call, mean: run() %.0f B, background() %.0f B (%.0f B/s with the screen open)",
  worst.run.sum / worst.run.n, worst.bg.sum / worst.bg.n, worst.run.sum / worst.run.n * 20))
print(string.format("script heap: %.1f KB after load + init", heap))
ALLOC, CHECK = false, true
collectgarbage("restart"); collectgarbage("collect")

-- ------------------------------------------------------------------ fuzz
local seed = tonumber(arg[3]) or 1
local N = tonumber(arg[4]) or 20000
math.randomseed(seed)
local R = math.random
local function pick(t) return t[R(#t)] end
local errs = 0
for round = 1, 20 do
  T = R(0, 1000000); HIDE = {}
  for n in pairs(IDS) do if R() < 0.1 then HIDE[n] = true end end
  local gs = getGeneralSettings
  if R() < 0.15 then getGeneralSettings = nil end
  load()
  getGeneralSettings = gs
  for _ = 1, N / 20 do
    local r = R()
    if r < 0.05 then link(false)
    elseif r < 0.5 then
      SENS.RQly = pick({0, 1, 100, 50, -5, 0.5, 99.9})
      SENS.Sats = pick({0, 3, 14, 40, 255, 2.5, nil})
      SENS.GPS = pick({0, {lat = 0, lon = 0}, {lat = 91, lon = 0}, {lat = -89.999999, lon = 179.999999},
                       {lat = R() * 180 - 90, lon = R() * 360 - 180}, {lat = 45.5}, {}, "x"})
      SENS.RxBt = pick({0, 16.6, 25.2, 0.05, 99.95, 3.14159, 255.5, nil})
      SENS.TPWR = pick({0, 10, 25, 100, 250, 500, 1000, 2000, nil})
      SENS["1RSS"] = pick({0, -1, -30, -38, -110, -128, -200, 10, nil})
      SENS["2RSS"] = pick({0, -1, -30, -71, -110, -128, -200, 10, nil})
      SENS.FM = pick({"ACRO", "AIR*", "ANGL!", "!FS!", "OK", "WAIT", "!ERR", "", 0, "HOR?", "CRS",
                      "MODENAMETOOLONG", nil})
      TXV = pick({0, 7.9, 8.4, 12.6, 6.05, 99.99, 6.6, 7.0, 7.05, -3, 0 / 0, 1 / 0, -1 / 0, 1e30})
    elseif r < 0.55 then
      GS = pick({GS0, nil, 5, {}, {battMin = 6.6}, {battMin = 8.4, battMax = 6.6, battWarn = 7},
                 {battMin = 3.3, battMax = 4.2, battWarn = 3.5}, {battMin = 9, battMax = 12.6, battWarn = 1},
                 {battMin = 6.6, battMax = 8.4, battWarn = 8.3}, {battMin = 6.6, battMax = 8.4, battWarn = 6.7},
                 {battMin = 6.6, battMax = 6.7, battWarn = 6.65}, {battMin = 0, battMax = 99.9, battWarn = 50},
                 {battMin = "6.6", battMax = 8.4}, {battMin = 0 / 0, battMax = 0 / 0, battWarn = 0 / 0},
                 {battMin = -1 / 0, battMax = 1 / 0, battWarn = 7}, {battMin = 1e30, battMax = 2e30},
                 {battMin = 6.6, battMax = 8.4, battWarn = 1 / 0}, {battMin = -50, battMax = 49, battWarn = 0}})
    end
    CLOCK.hour, CLOCK.min = R(0, 23), R(0, 59)
    T = T + pick({1, 5, 5, 5, 20, 21, 50, 100, 6000, 360000})
    local ok, e
    if R() < 0.3 then ok, e = pcall(bg) else
      REC = {}
      ok, e = pcall(run, pick({0, 0, 0, 100, 101}))
      REC = nil
    end
    if not ok then errs = errs + 1 if errs < 5 then print("fuzz error: " .. tostring(e)) end end
  end
end
print(string.format("fuzz seed %d: %d calls, %d errors", seed, N, errs))
if errs > 0 then FAIL = FAIL + 1 end
print(FAIL == 0 and "ALL OK" or (FAIL .. " FAILED"))
os.exit(FAIL == 0 and 0 or 1)
