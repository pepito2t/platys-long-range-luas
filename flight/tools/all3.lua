-- all3.lua: preflt, recovr and flight loaded together in one Lua state, as on the radio
-- (three telemetry screens, one shown at a time), driven through one flight.
--   lua5.2    all3.lua [src|strip]      (EdgeTX 2.9 / 2.10)
--   lua5.3-32 all3.lua [src|strip]      (EdgeTX 2.11+, 32-bit numbers)
-- src: scripts loaded from .lua (debug info kept); strip: loaded from stripped bytecode
-- (luac -s), as the radio does from the .luac it writes after the first load.
-- Every 50 ms cycle: the shown screen's run() and the two others' background(); in a second
-- pass also the shown screen's background(). The second pass is what EdgeTX 2.10 does
-- (interface.cpp calls background() of every telemetry script, the shown one included).
-- Prints per script and per cycle: worst / mean VM instructions, C calls, garbage, heap.

local MODE = arg[1] or "src"
local LUAC = arg[2]                       -- luac binary for strip mode
local here = (arg[0]:match("^(.*)/") or ".") .. "/"
local ROOT = here .. "../../"
local PATHS = {
  preflt = ROOT .. "preflt/SCRIPTS/TELEMETRY/preflt.lua",
  recovr = ROOT .. "recovr/SCRIPTS/TELEMETRY/recovr.lua",
  flight = ROOT .. "flight/SCRIPTS/TELEMETRY/flight.lua",
}
-- WING=1 in the environment: wing.lua takes flight's place (same sensors, same slot)
if (os.getenv("WING") or "") ~= "" then PATHS.flight = ROOT .. "wing/SCRIPTS/TELEMETRY/wing.lua" end
local ORDER = {"preflt", "recovr", "flight"}
if arg[3] then ORDER = arg[3] == "none" and {} or {arg[3]} end  -- one script alone, or none (harness)
local floor = math.floor
local dio = io                            -- the desktop io, before the radio's replaces it

-- ------------------------------------------------------------------ mocks
local T = 0
local SENS = {}
local NAMES, IDS = {}, {}
for i, n in ipairs({"RQly", "Ptch", "Roll", "Yaw", "GSpd", "Alt", "GAlt", "VSpd", "Hdg", "GPS",
                    "Sats", "FM", "Curr", "RxBt", "TPWR", "1RSS", "2RSS", "tx-voltage", "Capa"}) do
  IDS[n] = i; NAMES[i] = n
end
local NC = 0
local CLOCK = {year = 2026, mon = 12, day = 14, hour = 16, min = 24, sec = 0}
function getTime() NC = NC + 1 return T end
function getFieldInfo(n) NC = NC + 1 local i = IDS[n] if i then return {id = i, name = n} end end
function getDateTime() NC = NC + 1 return CLOCK end
function getGeneralSettings()          -- Radio Setup, as EdgeTX 2.10 builds it (preflt's TX bar)
  NC = NC + 1
  return {battWarn = 7.0, battMin = 6.599999904632568, battMax = 8.399999618530273, imperial = 0,
          language = "EN", voice = "en", gtimer = 0, timezone = 0, timezoneMinutes = 0, ppmunit = 0,
          stickMode = 0, beepMode = 0, hapticMode = 0, lcdContrast = 25, vBatWarn = 70}
end
function getValue(id)
  NC = NC + 1
  local n = type(id) == "string" and id or NAMES[id]
  local v = SENS[n]
  if v == nil then return 0 end
  return v
end
SMLSIZE, MIDSIZE, DBLSIZE = 0x200, 0x300, 0x400   -- no TINSIZE: B&W EdgeTX does not export it
INVERS, RIGHT, BOLD, FORCE, ERASE, DOTTED, SOLID = 2, 4, 0x40, 2, 4, 0x55, 0xFF
local function nop() NC = NC + 1 end
lcd = {clear = nop, drawText = nop, drawLine = nop, drawFilledRectangle = nop, drawRectangle = nop}
local FILES = {}
io = {
  open = function(n, m)
    NC = NC + 1
    if m == "r" then if not FILES[n] then return nil end return {n = n, s = FILES[n]} end
    FILES[n] = "" return {n = n}
  end,
  read = function(f, len) NC = NC + 1 return f.s:sub(1, len) end,
  write = function(f, s) NC = NC + 1 FILES[f.n] = FILES[f.n] .. s end,
  close = function() NC = NC + 1 end,
}
if not bit32 then bit32 = {bxor = load("return function(a, b) return a ~ b end")()} end

-- ------------------------------------------------------------------ load
local SRC = {}                            -- chunk source -> script name
local CHUNK = {}
for _, n in ipairs(ORDER) do
  if MODE == "strip" then
    local out = os.tmpname()
    assert(os.execute(LUAC .. " -s -o " .. out .. " \"" .. PATHS[n] .. "\""))
    local fh = dio.open(out, "rb"); CHUNK[n] = fh:read("*a"); fh:close(); os.remove(out)
    SRC["=?"] = "stripped"                -- stripped chunks have no source name
  else
    local fh = dio.open(PATHS[n], "rb"); CHUNK[n] = fh:read("*a"); fh:close()
  end
  SRC["@" .. n] = n
end
local S, HEAP = {}, {}
collectgarbage("collect")
local h0 = collectgarbage("count")
for _, n in ipairs(ORDER) do
  local hb = collectgarbage("count")
  local f = assert(load(CHUNK[n], "@" .. n, MODE == "strip" and "b" or "t"))
  S[n] = f(); f = nil
  if S[n].init then S[n].init() end
  collectgarbage("collect")
  HEAP[n] = collectgarbage("count") - hb
end
local HEAP_ALL = collectgarbage("count") - h0
local CHUNKS = 0
for _, c in pairs(CHUNK) do CHUNKS = CHUNKS + #c end
CHUNK = nil
collectgarbage("collect")
h0 = collectgarbage("count") - HEAP_ALL     -- the baseline without the chunks' text

-- ------------------------------------------------------------------ cost
local getinfo = debug.getinfo
local INS, CC = {}, 0
local CUR                                 -- script being called
local function count(ev)
  if ev == "count" then
    if SRC[getinfo(2, "S").source] then INS[CUR] = INS[CUR] + 1 end   -- not the mocks'
  elseif getinfo(2, "S").what == "C" and SRC[getinfo(3, "S").source] then
    CC = CC + 1
  end
end
local ALLOC = false
local W                                   -- per script, per kind: worst / sums
local CYC                                 -- per cycle totals
local function call(n, kind, ev)
  CUR = n
  INS[n] = 0
  local n0, m0 = NC, collectgarbage("count")
  CC = 0
  if ALLOC then
    if kind == "run" then S[n].run(ev or 0) else S[n].background() end
  else
    debug.sethook(count, "c", 1)
    if kind == "run" then S[n].run(ev or 0) else S[n].background() end
    debug.sethook()
  end
  local a = (collectgarbage("count") - m0) * 1024
  local i, c = INS[n], CC + NC - n0
  local w = W[n][kind]
  if i > w.i then w.i, w.ti = i, T end
  if c > w.c then w.c = c end
  if a > w.a then w.a, w.ta = a, T end
  w.isum, w.asum, w.n = w.isum + i, w.asum + a, w.n + 1
  return i, c, a
end

-- one 50 ms cycle: the shown screen runs, the others run their background
local SHOWN, BOTH = "preflt", false
local function cycle(ev)
  T = T + 5
  collectgarbage("stop")
  local ti, tc, ta = 0, 0, 0
  for _, n in ipairs(ORDER) do
    local i, c, a
    if n == SHOWN then
      if BOTH then
        local i2, c2, a2 = call(n, "bg")
        ti, tc, ta = ti + i2, tc + c2, ta + a2
      end
      i, c, a = call(n, "run", ev)
    else
      i, c, a = call(n, "bg")
    end
    ti, tc, ta = ti + i, tc + c, ta + a
  end
  collectgarbage("restart")
  if ti > CYC.i then CYC.i, CYC.ti, CYC.shown = ti, T, SHOWN end
  if tc > CYC.c then CYC.c = tc end
  if ta > CYC.a then CYC.a, CYC.ta = ta, T end
  CYC.isum, CYC.asum, CYC.n = CYC.isum + ti, CYC.asum + ta, CYC.n + 1
end
local function secs(s, ev) for _ = 1, floor(s * 20 + 0.5) do cycle(ev) end end

-- ------------------------------------------------------------------ the flight
local HLA, HLO, R2D = 45.50731, -73.55912, 57.29578
local function quad(t, dist, brg, alt)          -- sensors of a quad in flight at time t (s)
  local b = brg / R2D
  SENS.GPS = {lat = HLA + dist * math.cos(b) / 111195,
              lon = HLO + dist * math.sin(b) / (111195 * math.cos(HLA / R2D))}
  SENS.GAlt, SENS.Alt = 300 + alt, alt
  SENS.Ptch = math.sin(t * 0.7) * 0.6 - 0.4
  SENS.Roll = math.sin(t * 0.43) * 1.2
  SENS.Yaw = (t * 0.1) % 6.28 - 3.14
  SENS.GSpd, SENS.VSpd, SENS.Hdg = 80 + 40 * math.sin(t * 0.1), math.sin(t * 0.3) * 4, (brg + 180) % 360
  SENS.Curr, SENS.RxBt, SENS.Capa = 40 + 20 * math.sin(t), 22.8 - t / 600, 3 + t * 10
  SENS.FM = floor(t / 20) % 3 == 2 and "ANGL" or "AIR"            -- a mode switch now and then
  SENS.RQly = 100 - floor(t / 30) % 40
  SENS["1RSS"], SENS["2RSS"] = -60 - floor(t / 20) % 40, -62 - floor(t / 25) % 40
end
local function lose() for k in pairs(SENS) do SENS[k] = nil end SENS["tx-voltage"] = 7.9 end

local function flight()
  W, CYC = {}, {i = 0, c = 0, a = 0, isum = 0, asum = 0, n = 0}
  for _, n in ipairs(ORDER) do
    W[n] = {run = {i = 0, c = 0, a = 0, isum = 0, asum = 0, n = 0},
            bg = {i = 0, c = 0, a = 0, isum = 0, asum = 0, n = 0}}
  end
  T = T + 100000; lose()                                            -- clocks only go forward
  SHOWN = "preflt"; secs(5)                                         -- radio on, no quad
  SENS.RQly, SENS.TPWR, SENS["1RSS"], SENS["2RSS"], SENS.RxBt = 100, 100, -40, -42, 25.1
  SENS.Sats, SENS.GPS, SENS.FM, SENS.GAlt = 3, {lat = 0, lon = 0}, "AIR*", 0
  secs(20)                                                          -- link, no fix yet
  SENS.Sats, SENS.GPS, SENS.GAlt = 11, {lat = HLA, lon = HLO}, 300
  secs(30)                                                          -- fix on the bench
  SHOWN = "recovr"; secs(5)
  SHOWN = "flight"; secs(5)
  SENS.FM, SENS.Capa = "AIR", 3                                     -- armed
  local t0 = T
  for k = 1, 20 * 600 do                                            -- 10 min out and back
    local t = (T - t0) / 100
    local d = t < 300 and t * 40 or (600 - t) * 40
    quad(t, d, 140, 50 + d / 20)
    if k % 2400 == 1200 then SHOWN = "recovr" elseif k % 2400 == 1400 then SHOWN = "preflt"
    elseif k % 2400 == 1600 then SHOWN = "flight" end
    cycle(k % 300 == 0 and 100 or 0)                                -- a key now and then
  end
  for k = 1, 600 do                                                 -- screens flicked every 1.5 s
    quad(k / 20, 8000, 200, 400)
    SHOWN = ORDER[floor(k / 30) % math.max(#ORDER, 1) + 1]
    cycle()
  end
  lose(); SHOWN = "flight"; secs(30)                                -- link lost
  SHOWN = "recovr"; secs(90)
  SHOWN = "preflt"; secs(10)
  for p = -90, 90, 10 do                                            -- attitude sweep, flight shown
    for r = -180, 180, 10 do
      quad(0, 12640, (p * 13) % 360, 1250)
      SENS.Ptch, SENS.Roll, SENS.VSpd = -p / R2D, r / R2D, (r % 21) - 10
      SHOWN = "flight"; secs(0.2)
    end
  end
end

local function report(label)
  print(label)
  for _, n in ipairs(ORDER) do
    for _, k in ipairs({"run", "bg"}) do
      local w = W[n][k]
      if w.n > 0 then
        print(string.format("  %-6s %-4s worst %5d instr %4d C calls   mean %6.1f instr   (%d calls)",
          n, k == "run" and "run" or "bg", w.i, w.c, w.isum / w.n, w.n))
      end
    end
  end
  print(string.format("  cycle       worst %5d instr %4d C calls   mean %6.1f instr   (shown: %s)",
    CYC.i, CYC.c, CYC.isum / CYC.n, CYC.shown))
end

flight()
if MODE ~= "strip" then
  report("shown run() + other background()")
  BOTH = true; flight(); BOTH = false
  report("EdgeTX: shown run() + background() of all three")
end
ALLOC = true
flight()
print("garbage")
for _, n in ipairs(ORDER) do
  print(string.format("  %-6s run worst %5.0f B (t=%d) mean %5.1f B   bg worst %5.0f B mean %5.1f B", n,
    W[n].run.a, W[n].run.ta or 0, W[n].run.asum / W[n].run.n, W[n].bg.a, W[n].bg.asum / W[n].bg.n))
end
print(string.format("  cycle  worst %5.0f B (t=%d), mean %.1f B per 50 ms = %.0f B/s",
  CYC.a, CYC.ta or 0, CYC.asum / CYC.n, CYC.asum / CYC.n * 20))
W, CYC = nil                              -- the harness's own tables
for _ = 1, 12 do collectgarbage("collect") end   -- the string table halves once per collection
print(string.format("heap (%s, %s, 64-bit Mac): preflt %.1f KB, recovr %.1f KB, flight %.1f KB; all three %.1f KB after load, %.1f KB after the flight",
  _VERSION, MODE, HEAP.preflt or 0, HEAP.recovr or 0, HEAP.flight or 0, HEAP_ALL, collectgarbage("count") - h0))
