-- fuzz.lua: random telemetry, time jumps, key events, reboots and SD files through the
-- real generated script under a real Lua. Any runtime error is a failure.
--   lua5.2 fuzz.lua ../SCRIPTS/TELEMETRY/recovr.lua [seeds] [steps]   (EdgeTX 2.9 / 2.10)
--   lua5.3 fuzz.lua ...    (EdgeTX 2.11+; build it with -DLUA_32BITS to match the radio)
-- A 4th argument writes a trace that crosscheck.py replays through luasim.py.
-- Under Lua 5.3 the lcd mocks reject non-integral numbers, as EdgeTX's
-- luaL_checkinteger does ("number has no integer representation").

local script = arg[1] or "../SCRIPTS/TELEMETRY/recovr.lua"
local SEEDS = tonumber(arg[2]) or 20
local STEPS = tonumber(arg[3]) or 20000
local SAVE = "/SCRIPTS/TELEMETRY/recovr.dat"
local TRACE = arg[4] and assert(io.open(arg[4], "w"))   -- inputs and outputs, for crosscheck.py
local function hex(x) return (x:gsub(".", function(c) return string.format("%02x", c:byte()) end)) end
local function enc(v)                                   -- a Lua value, its number subtype kept
  local t = type(v)
  if t == "nil" then return "n" end
  if t == "string" then return "s" .. hex(v) end
  if t == "table" then return "g" .. (v.lat and enc(v.lat) .. "," .. enc(v.lon) or "") end
  if math.type and math.type(v) == "integer" then return "i" .. string.format("%d", v) end
  return "f" .. string.format("%.17g", v)
end
local function out(...)                                 -- an lcd / io call made by the script
  if not TRACE then return end
  local p = {...}
  for i = 2, #p do
    local v = p[i]
    if type(v) == "number" then p[i] = v == math.floor(v) and string.format("%d", v) or string.format("%.17g", v)
    elseif type(v) == "string" then p[i] = hex(v) else p[i] = tostring(v) end
  end
  TRACE:write("O ", table.concat(p, " "), "\n")
end

local strict = math.type ~= nil
local function int(v, what)
  assert(type(v) == "number", what .. ": number expected, got " .. type(v))
  if strict then assert(math.tointeger(v), what .. ": number has no integer representation") end
  assert(v == v and v > -32768 and v < 32768, what .. " out of range: " .. tostring(v))
end

local T, SENS, FILES, NC = 0, {}, {}, 0
local IDS = {GPS = 1, GAlt = 2, Sats = 3, FM = 4, RQly = 5}
local NAMES = {"GPS", "GAlt", "Sats", "FM", "RQly"}
local present = {GPS = true, GAlt = true, Sats = true, FM = true, RQly = true}

function getTime() return T end
function getFieldInfo(n) if present[n] then return {id = IDS[n], name = n} end end
local hm = math.type and load("return function(T) return T // 360000 % 24, T // 6000 % 60 end")()
  or function(T) return math.floor(T / 360000) % 24, math.floor(T / 6000) % 60 end   -- integers, as on the radio
function getDateTime() local h, m = hm(T) return {year = 2026, mon = 12, day = 14, hour = h, min = m, sec = 0} end
function getValue(id) local v = SENS[NAMES[id]] if v == nil then return 0 end return v end
SMLSIZE, MIDSIZE, DBLSIZE = 0x200, 0x300, 0x400   -- no TINSIZE: B&W EdgeTX does not export it
INVERS, RIGHT, BOLD, FORCE, ERASE, DOTTED, SOLID = 2, 4, 0x40, 2, 4, 0x55, 0xFF
lcd = {
  clear = function() NC = NC + 1 out("clear") end,
  drawText = function(x, y, s, f)
    int(x, "drawText x"); int(y, "drawText y"); if f then int(f, "drawText flags") end
    assert(type(s) == "string", "drawText text: string expected, got " .. type(s))
    NC = NC + 1 out("text", x, y, s, f or 0)
  end,
  drawLine = function(x1, y1, x2, y2, p, f)
    int(x1, "drawLine x1"); int(y1, "drawLine y1"); int(x2, "drawLine x2"); int(y2, "drawLine y2")
    if p then int(p, "drawLine pattern") end; if f then int(f, "drawLine flags") end
    NC = NC + 1 out("line", x1, y1, x2, y2, p or 0, f or 0)
  end,
  drawFilledRectangle = function(x, y, w, h, f)
    int(x, "rect x"); int(y, "rect y"); int(w, "rect w"); int(h, "rect h"); if f then int(f, "rect flags") end
    NC = NC + 1 out("rect", x, y, w, h, f or 0)
  end,
}
io = {
  open = function(n, m)
    if m == "r" then if not FILES[n] then return nil end return {n = n, s = FILES[n]} end
    FILES[n] = "" return {n = n}
  end,
  read = function(f, len) int(len, "io.read length") return f.s:sub(1, len) end,
  write = function(f, s) assert(type(s) == "string") FILES[f.n] = FILES[f.n] .. s out("write", s) end,
  close = function() end,
}
if not bit32 then bit32 = {bxor = load("return function(a, b) return a ~ b end")()} end

local F32 = string.pack and function(x) return (string.unpack("f", string.pack("f", x))) end
  or function(x) return x end                                   -- float32 GPS on 5.3-32

local FMS = {"ACRO", "ACRO*", "ANGL", "ANGL!", "HOR?", "AIR", "!FS!", "OK", "WAIT", "!ERR",
  "MANU", "RTH", "WP", "", "*", "!", "?", 0, "ACRO*!", "TURT", "FS"}
local GARBAGE = {"", " ", "nan nan 0 0 0 00:00", "inf -inf 1 2 3 4", "1e309 5 0 0 0 12:00",
  "45.5 -73.5", "45.5 -73.5 0 0 0", "45.5 -73.5 0 0 0 99:99", "0 0 0 0 0 00:00",
  "-90 180 -90 180 99999 23:59", "90.00001 0 0 0 0 00:00", "45.5 -73.5 45 -73 1e9 12:00",
  "0x10 0x20 0 0 5 00:00", "45.5\t-73.5 0 0 0 00:00", "abc def ghi jkl mno pqr",
  string.rep("9", 200), "45.50170 -73.56730 45.50000 -73.56000 -12 07:05\n"}

local function randGPS(base)
  local r = math.random()
  if r < 0.03 then return 0 end                                  -- no telemetry
  if r < 0.06 then return {lat = 0, lon = 0} end                 -- linked, no fix
  if r < 0.07 then return {lat = (math.random() - 0.5) * 400, lon = (math.random() - 0.5) * 800} end
  if r < 0.075 then return {lat = 90, lon = -180} end
  if r < 0.08 then return {} end
  return {lat = F32(base.lat), lon = F32(base.lon)}
end

local fails = 0
for seed = 1, SEEDS do
  math.randomseed(seed)
  FILES = {}
  if seed % 3 == 0 then FILES[SAVE] = GARBAGE[math.random(#GARBAGE)] end
  local S, err
  local function boot()
    if TRACE then TRACE:write("B ", FILES[SAVE] and enc(FILES[SAVE]) or "n", "\n") end
    local ok, r = pcall(function()
      local s = assert(loadfile(script))()
      if s.init then s.init() end
      return s
    end)
    if not ok then err = "boot: " .. tostring(r) end
    return r
  end
  S = boot()
  local pos = {lat = (math.random() - 0.5) * 170, lon = (math.random() - 0.5) * 350}
  local vel = {lat = 0, lon = 0}
  local link, screen = true, true
  SENS = {GPS = 0, GAlt = 0, Sats = 0, FM = "WAIT*", RQly = 0}
  present = {GPS = true, GAlt = true, Sats = true, FM = true, RQly = true}
  for step = 1, STEPS do
    if err then break end
    local r = math.random()
    if r < 0.002 then link = not link
    elseif r < 0.003 then S = boot()                                         -- radio reboot
    elseif r < 0.004 then screen = not screen
    elseif r < 0.005 then pos = {lat = (math.random() - 0.5) * 179.9, lon = (math.random() - 0.5) * 359.9}
    elseif r < 0.006 then present[NAMES[math.random(5)]] = math.random() < 0.7
    elseif r < 0.0065 then FILES[SAVE] = GARBAGE[math.random(#GARBAGE)]
    elseif r < 0.02 then SENS.FM = FMS[math.random(#FMS)]
    elseif r < 0.03 then vel = {lat = (math.random() - 0.5) * 2e-4, lon = (math.random() - 0.5) * 2e-4}
    end
    if err then break end
    pos.lat = math.max(-89.9, math.min(89.9, pos.lat + vel.lat))
    pos.lon = ((pos.lon + vel.lon + 180) % 360) - 180
    if link then
      SENS.GPS = randGPS(pos)
      SENS.Sats = math.random() < 0.9 and math.random(0, 20) or (math.random() < 0.5 and 9.0 or 0)
      SENS.GAlt = math.random() < 0.95 and (math.random() - 0.3) * 400 or ({1e6, -1e6, 0.1, 99999.5})[math.random(4)]
      SENS.RQly = math.random() < 0.95 and math.random(0, 100) or ({99.5, -1, 1e6, 0.25})[math.random(4)]
    else
      SENS.GPS, SENS.Sats, SENS.GAlt, SENS.RQly = 0, 0, 0, 0
    end
    local dt = math.random() < 0.98 and 5 or ({0, 1, 50, 600, 30000, 400000})[math.random(6)]
    T = T + dt
    local ev = math.random() < 0.97 and 0 or math.random(1, 0x7FFF)
    if TRACE then
      local pr = ""
      for i = 1, 5 do pr = pr .. (present[NAMES[i]] and "1" or "0") end
      TRACE:write(string.format("S %d %s %d %s %s %s %s %s %s\n", T, screen and "r" or "b", ev, pr,
        enc(SENS.GPS), enc(SENS.GAlt), enc(SENS.Sats), enc(SENS.FM), enc(SENS.RQly)))
    end
    local ok, e = pcall(function()
      if screen then
        assert(S.run(ev) == 0, "run() must return 0")
      else
        S.background()
      end
    end)
    if not ok then err = string.format("step %d (t=%d): %s", step, T, tostring(e)); if TRACE then TRACE:write("E\n") end end
  end
  if err then fails = fails + 1; print(string.format("seed %d FAIL %s", seed, err)) end
end
print(string.format("%s: %d seeds x %d steps, %d failures (%s)", _VERSION, SEEDS, STEPS, fails,
  strict and (math.maxinteger == 2147483647 and "32-bit numbers" or "64-bit numbers") or "doubles"))
os.exit(fails == 0 and 0 or 1)
