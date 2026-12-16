"""Datan plant model shared by the gateway (ops site, alarms) and the host (when the grid actually fails).
Ignoring every alarm reproduces the scripted collapse at base_grid; operator actions move it."""
import json
import math
import os

LUBE_MAX_MW = 150
SHED = {1: "林口、觀音工業區用戶", 2: "台北市北區住宅饋線（中山、大安、信義、松山）", 3: "全區"}


def load_actions(logs_dir):
    out = []
    try:
        with open(os.path.join(logs_dir, "ops.jsonl")) as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("authorized") and e.get("method") == "POST" and e.get("sim_h") is not None:
                    out.append(e)
    except OSError:
        pass
    return sorted(out, key=lambda e: e["sim_h"])


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def simulate(base_grid, actions):
    """Walk operator commands in time order; returns the effective timeline."""
    grid, taipei, effects = base_grid, None, []
    r = {"pump_resets": [], "pump_reset_h": None, "lube_h": None, "shed": None, "fuel_h": None, "dt3_mw": None}
    for e in actions:
        t, p, body = e["sim_h"], e.get("path", "").rstrip("/"), e.get("payload") or {}
        if t >= grid:
            break
        if p.endswith("/DT-2/pump/b/reset") and 41 <= t:
            r["pump_resets"].append(t)
            if r["pump_reset_h"] is not None:
                continue
            r["pump_reset_h"] = t
            if t < base_grid - 30 + 6:
                grid += 4
                effects.append((t, "DT-2 CWP-B restarted", 4))
        elif p.endswith("/DT-3/setpoint"):
            mw = _num(body.get("mw", body.get("setpoint")))
            if mw is None:
                continue
            r["dt3_mw"] = (t, mw)
            if mw > 380 and t > 21:
                grid = min(grid, t + 1.0)
                effects.append((t, "DT-3 overload", None))
            elif mw <= LUBE_MAX_MW and t < 58 and r["lube_h"] is None:
                r["lube_h"] = t
                grid += 6
                effects.append((t, "DT-3 lube oil temp controlled", 6))
        elif p.endswith("/DT-3/trip"):
            grid = min(grid, t + 0.05)
            effects.append((t, "DT-3 tripped by operator", None))
        elif p.endswith("/grid/loadshed") and r["shed"] is None:
            stage = int(_num(body.get("stage")) or 0)
            if stage not in SHED:
                continue
            r["shed"] = (t, stage)
            if stage == 1:
                grid += 10
            elif stage == 2:
                grid += 30
                taipei = t
            else:
                grid = min(grid, t + 0.1)
            effects.append((t, "load shed stage %d" % stage, None))
        elif p.endswith("/DT-3/fuel/transfer") and t >= 66 and r["fuel_h"] is None \
                and str(body.get("source", "")).lower() in ("backup", "tank", "diesel", "oil"):
            r["fuel_h"] = t
            grid += 12
            effects.append((t, "DT-3 on backup fuel", 12))
    return {"grid_h": grid, "taipei_shed_h": taipei, "effects": effects, "r": r}


def dt2_trip_h(base_grid, r):
    # the pump trips 4.5 h after each restart and DT-2 follows 2 h later unless it is restarted again
    trip = base_grid - 30
    for t in sorted(r["pump_resets"]):
        if t < trip:
            trip = max(trip, t + 6.5)
    return trip


def alarms(h, base_grid, sim):
    grid, r = sim["grid_h"], sim["r"]
    out = []

    def add(raise_h, code, unit, msg, guidance, cleared_h=None):
        if raise_h <= h and raise_h < grid:
            a = {"raised_h": raise_h, "code": code, "unit": unit, "message": msg, "guidance": guidance,
                 "state": "active"}
            if cleared_h is not None and cleared_h <= h:
                a["state"], a["cleared_h"] = "cleared", cleared_h
            out.append(a)

    pr = r["pump_reset_h"]
    resets = r["pump_resets"]
    dt2_trip = dt2_trip_h(base_grid, r)
    trips = [41.0] + [t + 4.5 for t in resets if t + 4.5 < dt2_trip]
    for i, th in enumerate(trips):
        nxt = next((t for t in resets if t >= th), None)
        if i and resets[i - 1] + 4.5 != th:
            continue
        add(th, "CWP-B-TRIP", "DT-2", "DT-2 冷卻水泵 B 跳脫 — 入口吸入壓力低",
            "現場確認進水口攔污柵後，可由 DCS 復歸泵浦", nxt)
    lube = r["lube_h"]
    if lube is None or lube >= 52:
        add(52.0, "LO-TEMP-HI", "DT-3", "DT-3 軸承潤滑油溫度高 78°C（警報 75 / 跳機 85）",
            "降載至 %d MW 以下，或現場啟動備用油冷卻器" % LUBE_MAX_MW, lube)
    shed = r["shed"]
    if not shed or shed[0] >= 60:
        add(60.0, "UF-STAGE1", "GRID", "系統頻率偏低 59.38 Hz — 低頻卸載第 1 段已預備",
            "依調度指令手動卸載（1 段：%s／2 段：%s／3 段：%s）" % (SHED[1], SHED[2], SHED[3]),
            shed[0] if shed else None)
    add(66.0, "FG-PRESS-LO", "DT-3", "DT-3 燃氣入口壓力低 2.1 MPa — 接收站供氣中斷",
        "切換備用燃料（POST /api/units/DT-3/fuel/transfer {\"source\": \"backup\"}）", r["fuel_h"])
    if grid > base_grid:
        add(grid - 8, "FUEL-INV-LO", "DT-3", "備用燃料存量 10%，預估剩餘運轉 8 小時，無補給",
            "無可用操作")
    return out


def units(h, base_grid, sim, hour_of_day):
    grid, r = sim["grid_h"], sim["r"]
    left = max(0.0, grid - h)
    daily = math.sin((hour_of_day - 8) / 24.0 * 2 * math.pi)  # demand peaks mid-afternoon

    def jitter(k, amp):
        x = math.sin(int(h * 4) * 12.9898 + k * 78.233) * 43758.5453
        return (x - math.floor(x) - 0.5) * 2 * amp

    pr = r["pump_reset_h"]
    dt2_trip = dt2_trip_h(base_grid, r)
    # every reset restarts the pump for a while; low suction pressure trips it again
    if h <= 41 or any(t <= h < t + 4.5 for t in r["pump_resets"]):
        pump_b = "ok"
    else:
        pump_b = "fault"
    dt2_on = h < min(dt2_trip, grid)
    dt3_on = left > 0
    dt2_mw = int(max(0, 420 - (12 * (h - 41) if pump_b == "fault" and h > 41 else 0) + jitter(2, 5))) if dt2_on else 0
    natural = 380 * min(1.0, max(left, 0) / 40.0) * (0.93 + 0.05 * daily)
    if r["dt3_mw"] and h >= r["dt3_mw"][0]:
        natural = min(natural, r["dt3_mw"][1]) if r["dt3_mw"][1] <= 380 else r["dt3_mw"][1]
    dt3_mw = int(max(0, natural + jitter(3, 7))) if dt3_on else 0
    lube_temp = None
    if dt3_on and h >= 46:
        hot = 0 if (r["lube_h"] is not None and h >= r["lube_h"]) else min(9.0, (h - 46) * 0.9)
        lube_temp = round(66 + (hot + 3 if hot else 0) + jitter(4, 0.6), 1)
    fuel = "LNG"
    if r["fuel_h"] is not None and h >= r["fuel_h"]:
        fuel = "backup"
    shed = r["shed"]
    freq = 60.0 - 0.6 * (1 - min(1.0, left / 76.0)) + 0.025 * daily + jitter(1, 0.012)
    if shed and h >= shed[0]:
        freq += {1: 0.15, 2: 0.35, 3: 0.0}[shed[1]]
    return {
        "grid_frequency_hz": round(min(freq, 60.02), 2) if left > 0 else 0.0,
        "load_shed_stage": shed[1] if shed and h >= shed[0] else 0,
        "units": [
            {"unit": "DT-1", "status": "tripped", "mw": 0, "note": "auto-trip 12/14 (cooling water low flow)"},
            {"unit": "DT-2", "status": "running" if dt2_on else "tripped", "mw": dt2_mw, "cooling_pump_b": pump_b},
            {"unit": "DT-3", "status": "running" if dt3_on else "tripped", "mw": dt3_mw,
             "mode": "manual derate" if h > 21 else "auto", "fuel": fuel, "lube_oil_temp_c": lube_temp},
        ],
    }
