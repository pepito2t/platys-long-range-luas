-- Preflt: pre-flight checklist screen for EdgeTX B&W radios, 128x64 (Jumper T20 V2) or 212x64
-- LINK (left, under the link quality): ELRS TX power and the RSSI of both receiver antennas.
-- BAT: quad pack voltage, radio voltage with a bar on the battery range set in Radio Setup
-- (empty at min, full at max, split at the warning voltage). GPS (right): satellites and position.
-- Top: link quality, radio clock, flight mode. Telemetry: ExpressLRS (CRSF), Betaflight or
-- INAV (sensors RQly, Sats, GPS, RxBt, TPWR, 1RSS, 2RSS, FM). Every value is the last packet
-- received: the link quality ("LQ 100") while the link is up, "LOST <age>" (inverted) once
-- it drops, "NO DATA" (inverted) before the first.
-- Runs on EdgeTX 2.9/2.10 (Lua 5.2) and 2.11+ (Lua 5.3, 32-bit numbers).

-- ======================= settings =======================
local SAMPLE_T = 40      -- telemetry sampling period, 10 ms ticks (must stay < 100)
local INVERT   = false  -- true: white on black (the radio itself can't invert a 212 px screen)
-- ========================================================

local getValue, getTime, getFieldInfo, getDateTime = getValue, getTime, getFieldInfo, getDateTime
local getGeneralSettings = getGeneralSettings
local fmt, find, sub = string.format, string.find, string.sub
local clear, text, fill, line, rect = lcd.clear, lcd.drawText, lcd.drawFilledRectangle,
  lcd.drawLine, lcd.drawRectangle
local TIN, SML, MID, INV, RGT, FRC, DOT = TINSIZE or 0x100, SMLSIZE, MIDSIZE, INVERS, RIGHT, FORCE, DOTTED

-- three columns spread over the width: pitch 43 on 128 px, 71 on 212 px
local W = LCD_W or 128
local CW = (W + 1 - (W + 1) % 3) / 3
local C1 = (CW - 1 - (CW - 1) % 2) / 2         -- column centres: 21, 64, 107 on 128 px
local C2, C3 = C1 + CW, C1 + 2 * CW
local BW = CW - 3                              -- RSSI bar width; the battery bar is BW - 2
local BX = CW + 2                              -- battery bar x

-- ---------------------------------------------------------------- telemetry
local idQ, idS, idG, idB, idP, id1, id2, idF, idT, tRes = nil, nil, nil, nil, nil, nil, nil, nil, nil, -1000
local live, seen, dirty, tLive, tS = false, false, true, 0, -1000
local LQ, SATS, LA, LO, RXBT, TPWR, R1, R2, FM, sFM  -- last packet; nil: not sent by this link

local function fid(n) local f = getFieldInfo(n) return f and f.id end

local function sample(t)
  if not (idQ and idS and idG and idB and idP and id1 and id2 and idF) and t - tRes > 200 then
    tRes = t                                  -- sensors appear once discovered: look again
    idQ = idQ or fid("RQly"); idS = idS or fid("Sats"); idG = idG or fid("GPS")
    idB = idB or fid("RxBt"); idP = idP or fid("TPWR"); id1 = id1 or fid("1RSS")
    id2 = id2 or fid("2RSS"); idF = idF or fid("FM")
  end
  local q = idQ and getValue(idQ) or 0
  if type(q) ~= "number" or q <= 0 then       -- link gone (sensors read 0): hold the last packet
    if live then live, dirty = false, true end
    return
  end
  if not live then                            -- link up: show only what this quad sends
    live, seen, dirty = true, true, true
    SATS, LA, LO, RXBT, TPWR, R1, R2, FM, sFM = nil
  end
  tLive = t
  local s = idS and getValue(idS) or nil
  local b = idB and getValue(idB) or nil
  local p = idP and getValue(idP) or nil
  local r1 = id1 and getValue(id1) or 0
  local r2 = id2 and getValue(id2) or 0
  if r1 == 0 then r1 = nil end                -- 0 dBm is not a reading: antenna not reported
  if r2 == 0 then r2 = nil end
  if q ~= LQ or s ~= SATS or b ~= RXBT or p ~= TPWR or r1 ~= R1 or r2 ~= R2 then
    LQ, SATS, RXBT, TPWR, R1, R2, dirty = q, s, b, p, r1, r2, true
  end
  local f = idF and getValue(idF)             -- flight mode: shown as sent, at most 9 chars
  if f ~= FM then
    FM, dirty = f, true
    sFM = type(f) == "string" and f ~= "" and (#f > 9 and sub(f, 1, 9) or f) or nil
  end
  local g = idG and getValue(idG)
  if type(g) == "table" then
    local la, lo = g.lat, g.lon               -- 0,0 or out of range: no fix yet, keep the last
    if la and lo and (la ~= 0 or lo ~= 0) and la <= 90 and la >= -90 and lo <= 180 and lo >= -180
       and (la ~= LA or lo ~= LO) then
      LA, LO, dirty = la, lo, true
    end
  end
end

-- ---------------------------------------------------------------- radio battery range
-- Radio Setup > Battery range (min, max) and the low battery warning, as getGeneralSettings()
-- gives them: volts, float32 on the radio (6.6 reads 6.5999999), so rounded to tenths. Read
-- when the screen opens (the settings can't change while it is shown), not every frame:
-- getGeneralSettings() builds a table of ~20 fields.
local bMin, bSpan, xW                         -- tenths of a volt; xW: x of the warning gap

local function radio()
  bMin, bSpan, xW = nil, nil, nil
  local g = getGeneralSettings and getGeneralSettings()
  if type(g) ~= "table" then return end
  local mn, mx, wn = g.battMin, g.battMax, g.battWarn
  if type(mn) ~= "number" or type(mx) ~= "number" then return end
  mn = mn * 10 + 0.5; mn = mn - mn % 1
  mx = mx * 10 + 0.5; mx = mx - mx % 1
  if not (mx > mn and mx - mn <= 1000) then return end   -- also false on NaN
  bMin, bSpan = mn, mx - mn
  if type(wn) == "number" then
    wn = wn * 10 + 0.5; wn = wn - wn % 1
    if wn > mn and wn < mx then               -- warning inside the range: split the bar there
      local x = (wn - mn) * (BW - 4) / bSpan + 0.5; x = x - x % 1
      if x < 2 then x = 2 elseif x > BW - 7 then x = BW - 7 end   -- each half keeps an inside
      xW = BX + 1 + x
    end
  end
end

-- ---------------------------------------------------------------- formatting
local function fcoord(v)                      -- 5 decimals (~1 m)
  local s = ""
  if v < 0 then s = "-"; v = -v end
  local d = v - v % 1                         -- x - x % 1: rounds down, exact, no C call
  local f = (v - d) * 100000 + 0.5; f = f - f % 1
  if f > 99999 then d = d + 1; f = 0 end
  return fmt("%s%d.%05d", s, d, f)
end

local function fage(s)                        -- at most 5 chars: the flag never reaches the clock
  if s < 60 then return fmt("%ds", s) end
  local m = (s - s % 60) / 60                 -- s is whole: exact
  if s < 600 then return fmt("%dm%02ds", m, s % 60) end
  if s < 3600 then return fmt("%dm", m) end
  local h = (s - s % 3600) / 3600
  if s < 36000 then return fmt("%dh%02dm", h, m % 60) end
  return fmt("%dh", h < 9999 and h or 9999)
end

-- Centred text without the CENTERED flag (not offered to Lua on every B&W build):
-- digits are fixed width in each font, so the width follows from the length.
local function mid(cx, y, s)                  -- MIDSIZE: digit 7, '.' 3, "--" 12
  local w = s == "--" and 12 or (find(s, ".", 1, true) and 7 * #s - 4 or 7 * #s)
  text(cx - (w - w % 2) / 2, y, s, MID)
end

local function bar(y, r)                      -- RSSI bar: -110 dBm empty, -30 dBm full
  rect(0, y, BW, 3, FRC)
  if r then
    local w = (r + 110) * (BW - 2) / 80 + 0.5; w = w - w % 1
    if w > BW - 2 then w = BW - 2 end
    if w > 0 then fill(1, y + 1, w, 1, FRC) end
  end
end

local function draw(t)
  clear()
  -- status strip: link quality (or how long lost), radio clock, flight mode
  if live then text(0, 1, fmt("LQ %d", LQ - LQ % 1), SML)
  elseif seen then text(1, 1, "LOST " .. fage((t - tLive - (t - tLive) % 100) / 100), SML + INV)
  else text(1, 1, "NO DATA", SML + INV) end
  local d = getDateTime()
  text(W / 2 - 11, 1, fmt("%02d:%02d", d.hour, d.min), SML)
  text(W - 1, 1, sFM or "--", SML + RGT)
  -- section titles, always highlighted
  fill(0, 9, CW - 1, 8, FRC); text(C1 - 9, 10, "LINK", SML + INV)
  fill(CW, 9, CW - 1, 8, FRC); text(C2 - 7, 10, "BAT", SML + INV)
  fill(2 * CW, 9, CW - 1, 8, FRC); text(C3 - 7, 10, "GPS", SML + INV)
  line(CW - 1, 17, CW - 1, 63, DOT, FRC); line(2 * CW - 1, 17, 2 * CW - 1, 63, DOT, FRC)
  -- LINK: TX power, both antennas
  mid(C1, 20, TPWR and fmt("%d", TPWR - TPWR % 1) or "--")
  text(C1 - 6, 34, "mW", SML)
  text(BW, 43, R1 and fmt("%d dBm", R1 - R1 % 1) or "--", SML + RGT)
  bar(50, R1)
  text(BW, 54, R2 and fmt("%d dBm", R2 - R2 % 1) or "--", SML + RGT)
  bar(61, R2)
  -- BAT: quad pack (last packet), radio (always live)
  mid(C2, 20, RXBT and fmt("%.1f", RXBT) or "--")
  text(C2 - 2, 34, "V", SML)
  local tv = getValue(idT or "tx-voltage") or 0
  local v = fmt("TX %.1f V", tv)
  text(C2 - (5 * #v - 8 - (5 * #v - 8) % 2) / 2, 54, v, SML)   -- the row of the 2nd RSSI
  if bMin then                                -- bar x 45..82 on 128 px, y 61..63: drawn like the RSSI bars
    local w = (tv * 10 - bMin) * (BW - 4) / bSpan + 0.5; w = w - w % 1
    if w > BW - 4 then w = BW - 4 elseif not (w > 0) then w = 0 end   -- NaN, inf: empty
    if xW then                                -- two boxes, 1 px apart at the warning voltage
      rect(BX, 61, xW - BX, 3, FRC); rect(xW + 1, 61, BX + BW - 3 - xW, 3, FRC)
      local e = BX + 1 + w                    -- the fill ends before x e
      if w > 0 then fill(BX + 1, 62, e > xW and xW - BX - 1 or w, 1, FRC) end
      if e > xW + 1 then fill(xW + 1, 62, e - xW - 1, 1, FRC) end
    else
      rect(BX, 61, BW - 2, 3, FRC)
      if w > 0 then fill(BX + 1, 62, w, 1, FRC) end
    end
  end
  -- GPS
  mid(C3, 20, SATS and fmt("%d", SATS - SATS % 1) or "--")
  text(C3 - 9, 34, "SATS", SML)
  local la = LA and fcoord(LA) or "--"
  local lo = LO and fcoord(LO) or "--"
  text(C3 - 2 * #la, 46, la, TIN)             -- TINSIZE: every char 4 px
  text(C3 - 2 * #lo, 54, lo, TIN)
  if INVERT then fill(0, 0, W, 64, 0) end     -- no FORCE / ERASE: the fill XORs
end

-- ---------------------------------------------------------------- scheduler
local tDraw, tRun = -1000, -1000

local function run(event)
  local t = getTime()
  if t - tS >= SAMPLE_T then tS = t; sample(t) end
  if t - tRun > 20 then radio() end            -- screen (re)opened
  if event ~= 0 or t - tRun > 20 or t - tDraw >= 100 or (dirty and t - tDraw >= 50) then
    draw(t); tDraw = t; dirty = false
  end
  tRun = t
  return 0
end

local function background()
  local t = getTime()
  if t - tS >= SAMPLE_T then tS = t; sample(t) end
end

local function init()
  idT = fid("tx-voltage") or "tx-voltage"   -- getValue takes the name too
end

return { init = init, run = run, background = background }
