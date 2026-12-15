-- test.lua: run the real flight.lua under a desktop Lua with EdgeTX mocks.
--   lua5.2    test.lua ../SCRIPTS/TELEMETRY/flight.lua frames.txt   (EdgeTX 2.9 / 2.10)
--   lua5.3-32 test.lua ../SCRIPTS/TELEMETRY/flight.lua frames.txt   (EdgeTX 2.11+)
-- 1. scenario: boot, link on the bench, arming (home), the four design states, loss,
--    another quad, sensors missing. Every lcd call of every frame goes to frames.txt
--    (check.py renders and checks them).
-- 2. sweep: every pitch (-90..90) x roll (-180..180) in 5 deg steps, with the home
--    all around: the worst run() the attitude can cost.
-- 3. cost: VM instructions, C calls of every run()/background() call; worst printed.
-- 4. garbage per call (second pass, no hook) and heap.
-- 5. fuzz: random sensor values, missing sensors, time jumps: no error, every lcd
--    argument an integer, every string within the screen's character set.
-- Exit code 0 only if every check passed.

local script, out = arg[1] or "../SCRIPTS/TELEMETRY/flight.lua", arg[2] or "frames.txt"
local FAIL = 0
local CHECK = true
local function fail(m) if not CHECK then return end FAIL = FAIL + 1 print("FAIL " .. m) end

-- ------------------------------------------------------------------ mocks
local T = 0
local SENS = {}                 -- name -> value; missing name: sensor not sent (reads 0)
local HIDE = {}                 -- name -> true: getFieldInfo does not know it
local NAMES, IDS = {}, {}
for i, n in ipairs({"RQly", "Ptch", "Roll", "Yaw", "GSpd", "Alt", "GAlt", "VSpd", "Hdg", "GPS",
                    "Sats", "FM", "Curr", "RxBt", "Capa"}) do IDS[n] = i; NAMES[i] = n end
local NC = 0
local CLOCK = {year = 2026, mon = 12, day = 14, hour = 16, min = 24, sec = 0}
local ALLOC = false
local REC                       -- current frame's calls, or nil

function getTime() NC = NC + 1 return T end
function getFieldInfo(n) NC = NC + 1 local i = IDS[n] if i and not HIDE[n] then return {id = i, name = n} end end
function getDateTime() NC = NC + 1 return CLOCK end
function getValue(id)
  NC = NC + 1
  local n = type(id) == "string" and id or NAMES[id]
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
    if a < 0 or a > 127 or c < 0 or c > 127 or b < 0 or b > 63 or d < 0 or d > 63 then
      error("line end off the screen (the radio drops the line) " .. a .. "," .. b .. " " .. c .. "," .. d, 2) end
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
  if not ALLOC then collectgarbage("collect") end
  collectgarbage("stop")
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
  if S.init then S.init() end
  collectgarbage("collect")
  run, bg = S.run, S.background
  return collectgarbage("count") - h0
end
local LAST                       -- calls of the last frame drawn
local SWEEP = false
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
  if i > w.i then w.i, w.ti, w.what = i, T, SWEEP end
  if c > w.c then w.c = c end
  if a > w.a then w.a, w.ta = a, T end
  if T - TLOAD > 300 and a > (w.s or 0) then w.s = a end
  w.sum, w.n = (w.sum or 0) + a, (w.n or 0) + 1
  w.isum = (w.isum or 0) + i
end
local function tick(sec, screen) for _ = 1, floor(sec * 20 + 0.5) do T = T + 5; step(screen) end end
local function flag()
  for _, s in ipairs(LAST) do
    local x, y, t = s:match("^T\t(%d+)\t(%d+)\t([^\t]*)")
    if y == "1" and (x == "0" or x == "1") then return t end
  end
end
local function right()            -- the text at the top right (flight mode)
  for _, s in ipairs(LAST) do
    local x, y, t = s:match("^T\t(%d+)\t(%d+)\t([^\t]*)")
    if y == "1" and x == "127" then return t end
  end
end
local function has(want)
  for _, s in ipairs(LAST) do if s:match("^T\t%d+\t%d+\t([^\t]*)") == want then return true end end
end
local function texts()
  local r = {}
  for _, s in ipairs(LAST) do r[#r + 1] = s:match("^T\t%d+\t%d+\t([^\t]*)") end
  return r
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

local HLA, HLO = 45.50731, -73.55912
local R2D = 57.29578
-- a design state (mockups_r3.STATES) as sensor values: home at bearing `home` and `dist` m
local function state(s, extra)
  local b = s.home / R2D
  local v = {RQly = s.lq or 100, Sats = 14, FM = "AIR", Capa = s.mah or 850,
    GPS = {lat = HLA - s.dist * math.cos(b) / 111195,
           lon = HLO - s.dist * math.sin(b) / (111195 * math.cos(HLA * 0.01745329))},
    Ptch = -s.pitch / R2D, Roll = s.roll / R2D, Yaw = 0, GSpd = s.spd, Alt = s.alt,
    GAlt = 300 + s.alt, VSpd = s.vs, Hdg = s.hdg, Curr = s.a, RxBt = s.v or 22.8}
  for k, x in pairs(extra or {}) do v[k] = x end
  return v
end
local HOVER = {pitch = 0, roll = 0, spd = 0, alt = 12, vs = 0.4, a = 8.6, hdg = 18, home = 200, dist = 6}
local CRUISE = {pitch = -35, roll = 10, spd = 96, alt = 1250, vs = -0.8, a = 45.2, hdg = 324, home = 141, dist = 8420}
local BACK = {pitch = -28, roll = -22, spd = 112, alt = 1180, vs = 1.6, a = 52.8, v = 21.4, hdg = 152, home = 131, dist = 12640}
local LOST = {pitch = -55, roll = 25, spd = 128, alt = 980, vs = -3.5, a = 61.0, v = 20.9, hdg = 331, home = 146, dist = 15300}

local function scenario()
  worst = {run = {i = 0, c = 0, a = 0}, bg = {i = 0, c = 0, a = 0}}
  T = 0
  local heap = load()
  link(false)
  tick(3, true)
  if flag() ~= "NO DATA" then fail("boot flag " .. tostring(flag())) end
  frame("No telemetry yet")
  -- on the bench at home, disarmed, then armed: home = last 6+ sat fix before arming
  link(true, state({pitch = 0, roll = 0, spd = 0, alt = 0, vs = 0, a = 0.4, hdg = 18, home = 0, dist = 0},
    {FM = "AIR*", Capa = 12}))
  tick(2, true)
  if flag() ~= "LQ 100" then fail("live flag " .. tostring(flag())) end
  if right() ~= "AIR*" then fail("flight mode " .. tostring(right())) end
  if not has("0.01") then fail("12 mAh not shown as 0.01 Ah") end
  frame("Live, disarmed on the bench")
  link(true, state(HOVER)); tick(2, true); frame("Hover after take-off")
  if right() ~= "AIR" then fail("armed flight mode " .. tostring(right())) end
  link(true, state(CRUISE)); tick(2, true); frame("Cruise out -35, bank 10")
  link(true, state(BACK)); tick(2, true); frame("Coming home -28, bank -22")
  link(true, state(LOST, {Capa = 1237.4})); tick(2, true)
  link(false)
  until_flag("LOST 12s", 20); frame("LOST 12s, frozen -55 / 25")
  if right() ~= "AIR" then fail("flight mode not held " .. tostring(right())) end
  if not has("1.24") then fail("1237.4 mAh not held as 1.24 Ah") end
  until_flag("LOST 2m05s", 200); frame("Lost 2 min")
  -- the screen closed for an hour, link back, the flight goes on
  for _ = 1, 3600 * 20 do T = T + 5; step(false) end
  link(true, state(CRUISE)); tick(1.5, true)
  for _, s in ipairs(texts()) do if s == "--" then fail("link back: value missing") end end
  -- steep attitudes (frames only checked for overlaps and rendered)
  link(true, state({pitch = -70, roll = 60, spd = 140, alt = 2300, vs = -9.6, a = 70.4, hdg = 2, home = 177, dist = 980}))
  tick(1, true); frame("Dive -70, bank 60")
  link(true, state({pitch = 40, roll = -120, spd = 35, alt = 45, vs = 12, a = 3.1, hdg = 271, home = 300, dist = 99994}))
  tick(1, true); frame("Pitch 40, bank -120")
  link(true, state({pitch = -15, roll = 180, spd = 61, alt = -4, vs = -0.1, a = 120.5, hdg = 90, home = 91, dist = 9996}))
  tick(1, true); frame("Inverted, alt below home")
  -- landed and disarmed, then lost: the next link is a new flight (home wiped)
  link(true, state(HOVER, {FM = "AIR*"})); tick(1, true)
  link(false); tick(2, true)
  link(true, {RQly = 87, RxBt = 8.1, FM = "ANGL*", Ptch = -0.05, Roll = -0.1, GSpd = 0, Alt = 3,
    VSpd = 0, Hdg = 270, Curr = 0.3}); tick(2, true)
  frame("Live, another quad (no GPS)")
  if right() ~= "ANGL*" then fail("other quad flight mode " .. tostring(right())) end
  local old = {["1.18"] = 1, ["112"] = 1, ["21.4"] = 1, ["52.8"] = 1, ["12.6"] = 1, ["12.64"] = 1, ["12"] = 1,
    ["6"] = 1, ["8.6"] = 1, ["22.8"] = 1, ["0.85"] = 1, ["AIR"] = 1, ["AIR*"] = 1}
  for _, s in ipairs(texts()) do if old[s] then fail("old quad value shown: " .. s) end end
  local dashes = 0
  for _, s in ipairs(texts()) do if s == "--" then dashes = dashes + 1 end end
  if dashes < 1 then fail("no GPS: distance not --") end
  -- widest values: 9-char flight mode against the clock, big capacity under the speed
  link(true, state(CRUISE, {FM = "MODENAMETOOLONG", Capa = 99999, Curr = 199.9, RxBt = 50.4}))
  tick(1, true); frame("Widest flight mode and capacity")
  if right() ~= "MODENAMET" then fail("long flight mode " .. tostring(right())) end
  -- sensors not discovered yet when the link comes up
  T = T + 100000; HIDE = {RQly = true}; load(); link(true, state(CRUISE)); tick(1, true)
  if flag() ~= "NO DATA" then fail("undiscovered RQly flag " .. tostring(flag())) end
  HIDE = {}; tick(3, true)
  if flag() ~= "LQ 100" then fail("flag after discovery " .. tostring(flag())) end
  -- pitch sign: Betaflight and INAV send Ptch + = nose down (their angle mode: stick forward = +),
  -- so a nose-down value must move the dotted pitch lines up the screen
  local function dottedY()
    local s, n = 0, 0
    for _, c in ipairs(LAST) do
      local y1, y2, p = c:match("^L\t%d+\t(%d+)\t%d+\t(%d+)\t(%d+)")
      if p and tonumber(p) == DOTTED then s, n = s + y1 + y2, n + 2 end
    end
    return n > 0 and s / n or nil
  end
  link(true, state(HOVER, {Ptch = 0.35})); tick(1, true); local down = dottedY()
  link(true, state(HOVER, {Ptch = -0.35})); tick(1, true); local up = dottedY()
  if not (down and up and down < up - 10) then
    fail("pitch sign: FC nose down 20 deg should raise the horizon (y " .. tostring(down) .. " vs " .. tostring(up) .. ")")
  end
  -- sweep: the attitude every 5 deg, home all around, 4 runs (2 samples) per attitude
  SWEEP = true
  for p = -90, 90, 5 do
    for r = -180, 180, 5 do
      link(true, state({pitch = p, roll = r, spd = 120, alt = 1250, vs = (r % 21) - 10, a = 52.8,
        hdg = (r * 7) % 360, home = (p * 13) % 360, dist = 12640}))
      tick(0.2, true)
    end
  end
  SWEEP = false
  return heap
end

local heap = scenario()
fh:close()
print(string.format("run(): worst %d VM instructions, %d C calls (t=%d%s), mean %.0f",
  worst.run.i, worst.run.c, worst.run.ti, worst.run.what and ", attitude sweep" or "",
  worst.run.isum / worst.run.n))
print(string.format("background(): worst %d VM instructions, %d C calls, mean %.1f", worst.bg.i,
  worst.bg.c, worst.bg.isum / worst.bg.n))
ALLOC, CHECK = true, false
fh = {write = function() end, close = function() end}
scenario()
print(string.format("garbage per call, worst: run() %.0f B (first call after load, t=%d), %.0f B after; background() %.0f B",
  worst.run.a, worst.run.ta, worst.run.s or 0, worst.bg.s or 0))
print(string.format("garbage per call, mean: run() %.0f B, background() %.0f B",
  worst.run.sum / worst.run.n, worst.bg.sum / worst.bg.n))
print(string.format("script heap: %.1f KB after load", heap))
ALLOC, CHECK = false, true
collectgarbage("restart"); collectgarbage("collect")

-- ------------------------------------------------------------------ fuzz
local seed = tonumber(arg[3]) or 1
local N = tonumber(arg[4]) or 40000
math.randomseed(seed)
local R = math.random
local function pick(t) return t[R(#t)] end
local errs = 0
for round = 1, 20 do
  T = R(0, 1000000); HIDE = {}
  for n in pairs(IDS) do if R() < 0.1 then HIDE[n] = true end end
  load()
  for _ = 1, N / 20 do
    local r = R()
    if r < 0.05 then link(false)
    elseif r < 0.6 then
      SENS.RQly = pick({0, 1, 100, 50, -5, 0.5, 99.9})
      SENS.Sats = pick({0, 3, 14, 40, 255, 2.5, nil})
      SENS.GPS = pick({0, {lat = 0, lon = 0}, {lat = 91, lon = 0}, {lat = -89.999999, lon = 179.999999},
                       {lat = R() * 180 - 90, lon = R() * 360 - 180}, {lat = 45.5}, {}, "x",
                       {lat = HLA + (R() - 0.5) * 0.3, lon = HLO + (R() - 0.5) * 0.3}})
      SENS.FM = pick({"ACRO", "AIR*", "ANGL!", "!FS!", "OK", "WAIT", "!ERR", "", 0, "HOR?", "CRS",
                      "MODENAMETOOLONG", nil})
      SENS.Ptch = pick({0, R() * 6.4 - 3.2, 1.5707963, -1.5707963, 3.1415926, 100, -100, 1e9, nil})
      SENS.Roll = pick({0, R() * 6.4 - 3.2, 3.1415926, -3.1415926, 0.7853981, 100, -1e9, nil})
      SENS.Yaw = pick({0, R() * 6.4 - 3.2, 3.1415926, -3.1415926, 1e6, nil})
      SENS.GSpd = pick({0, 96, 0.4, 2000, 65535, -1, 99.5, nil})
      SENS.Alt = pick({0, 12, -12, 999.4, 999.6, 9994.9, 9995, 99999, -32768, 1e7, -0.4, nil})
      SENS.GAlt = pick({0, 312, -50, 9000, nil})
      SENS.VSpd = pick({0, 0.04, 0.05, -0.05, 0.4, -3.5, 10, -10, 99, -327, R() * 40 - 20, nil})
      SENS.Hdg = pick({0, 359.6, 360, 359, 18, -1, 720, 655.35, R() * 360, nil})
      SENS.Curr = pick({0, 8.6, 999.95, 0.04, 250, -2, nil})
      SENS.RxBt = pick({0, 16.6, 25.2, 0.05, 99.95, 3.14159, 255.5, nil})
      SENS.Capa = pick({0, 1, 4.9, 5, 850, 1237.4, 9999.5, 65535, 1e7, -3, -1e9, nil})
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
