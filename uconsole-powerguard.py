#!/usr/bin/env python3
"""uconsole-powerguard: reliable power button / low-battery shutdown for the
ClockworkPi uConsole (AXP221/AXP223/AXP228 PMIC).

Why this exists
---------------
On some uConsole builds (seen on a CM5 adapter) the AXP PMIC's interrupt line
never reaches the SoC, so Linux never sees the power button. Holding the button
then only triggers the PMIC's own hard-off, which drops the PMIC's rails
(including the LCD) while the compute module keeps running from the battery:
you get a lit but black screen and have to pull the batteries.

What it does
------------
* Polls the PMIC's IRQ status register for the "long press" flag and performs a
  fast, clean shutdown while the PMIC is still alive (so power really cuts).
* Shuts down cleanly when the battery stays below LOW_V while discharging,
  before the PMIC's own under-voltage cutoff drops the rails.
* If the PMIC power-cycles anyway, it restores the rail settings it had at boot
  and re-initialises the display once the PMIC answers again.

Configuration: /etc/default/uconsole-powerguard (see that file).
"""
import glob, json, os, pwd, re, subprocess, time

CONF_FILE = "/etc/default/uconsole-powerguard"
STATE_DIR = "/var/lib/uconsole-powerguard"
SNAPSHOT = f"{STATE_DIR}/pmic-rails.json"

DEFAULTS = {
    "LOW_V": "3.10",          # clean shutdown below this battery voltage (V) ...
    "LOW_HOLD_S": "30",       # ... sustained this long while discharging (s)
    "PMIC_VOFF": "3.0",       # PMIC hard under-voltage cutoff, 2.6-3.3 V; keep below LOW_V
    "BATTERY_MAH": "0",       # fuel-gauge capacity (mAh) so 0% matches where your load cuts out; 0 = leave as is
    "LONG_PRESS_S": "2.5",    # hold time that counts as "shutdown": 1, 1.5, 2 or 2.5 s
    "HARD_OFF_S": "10",       # PMIC's own hard power-off on hold: 4, 6, 8 or 10 s
    "PMIC_LOST_S": "15",      # on battery: clean shutdown if the PMIC stays gone this long (0 = never)
    "BATTERY_MAX_MHZ": "1500",  # on battery: cap CPU clock (cuts current spikes/sag); 0 = no cap
    "WARN_PCT": "35,30",      # on battery: desktop notification when the battery % falls to each level
    "POLL_S": "0.5",
    "DRYRUN": "0",
}

# AXP22x registers
REG_PEK = 0x36
REG_VOFF = 0x31
REG_IRQ_STATUS3 = 0x4A
PEK_LONG = 0x01
# Rail registers saved at boot and restored after a PMIC power-cycle.
# Voltages first, then enables (0x10 last). DCDC voltages are deliberately not touched.
RAIL_VOLT_REGS = [0x15, 0x16, 0x17, 0x18, 0x19, 0x1A, 0x1B, 0x1C, 0x28, 0x29, 0x2A]
RAIL_EN_REGS = [0x12, 0x13, 0x10]


def log(msg):
    print(msg, flush=True)


def load_conf():
    conf = dict(DEFAULTS)
    try:
        for line in open(CONF_FILE):
            m = re.match(r"\s*([A-Z_]+)\s*=\s*\"?([^\"#\s]*)", line)
            if m and m.group(1) in conf:
                conf[m.group(1)] = m.group(2)
    except OSError:
        pass
    return conf


CONF = load_conf()
LOW_V = float(CONF["LOW_V"])
LOW_HOLD_S = float(CONF["LOW_HOLD_S"])
POLL_S = float(CONF["POLL_S"])
DRYRUN = CONF["DRYRUN"] == "1"


# ---------------------------------------------------------------- PMIC access
def find_pmic():
    for d in glob.glob("/sys/bus/i2c/devices/*-0034"):
        try:
            if open(f"{d}/name").read().startswith("axp"):
                return os.path.basename(d).split("-")[0]
        except OSError:
            pass
    raise SystemExit("No AXP PMIC found at I2C address 0x34")


BUS = find_pmic()


def rd(reg):
    r = subprocess.run(["i2cget", "-f", "-y", BUS, "0x34", hex(reg)],
                       capture_output=True, text=True)
    return int(r.stdout, 16) if r.returncode == 0 else None


def wr(reg, val):
    return subprocess.run(["i2cset", "-f", "-y", BUS, "0x34", hex(reg), hex(val)],
                          capture_output=True).returncode == 0


def find_supplies():
    bat = ac = None
    for d in glob.glob("/sys/class/power_supply/*"):
        try:
            t = open(f"{d}/type").read().strip()
        except OSError:
            continue
        if t == "Battery" and bat is None:
            bat = d
        elif t == "Mains" and ac is None:
            ac = d
    return bat, ac


BAT, AC = find_supplies()


def battery():
    """(voltage V, on_battery, current A) or None. Current is negative when discharging."""
    try:
        v = int(open(f"{BAT}/voltage_now").read()) / 1e6
        dis = open(f"{BAT}/status").read().strip() == "Discharging"
        ac = AC is not None and open(f"{AC}/online").read().strip() == "1"
        try:
            i = int(open(f"{BAT}/current_now").read()) / 1e6
        except (OSError, ValueError):
            i = 0.0
        return v, dis and not ac, -abs(i) if dis else abs(i)
    except (OSError, TypeError, ValueError):
        return None


# ------------------------------------------------------------ PMIC settings
def apply_settings():
    voff = min(max(round((float(CONF["PMIC_VOFF"]) - 2.6) / 0.1), 0), 7)
    lp = {"1": 0, "1.5": 1, "2": 2, "2.5": 3}.get(CONF["LONG_PRESS_S"], 3)
    ho = {"4": 0, "6": 1, "8": 2, "10": 3}.get(CONF["HARD_OFF_S"], 3)
    v = rd(REG_VOFF)
    if v is not None:
        wr(REG_VOFF, (v & 0xF8) | voff)
    v = rd(REG_PEK)
    if v is not None:
        # keep power-on time (7:6) and PWROK delay (2); set long-press (5:4),
        # enable hard-off (3) and its time (1:0)
        wr(REG_PEK, (v & 0xC4) | (lp << 4) | 0x08 | ho)
    try:
        mah = int(float(CONF["BATTERY_MAH"]))
    except ValueError:
        mah = 0
    if 500 <= mah <= 40000:
        # AXP22x 0xE0/0xE1: bit15 = value valid, bits14:0 = capacity / 1.456 mAh
        want = 0x8000 | min(0x7FFF, round(mah / 1.456))
        hi, lo = rd(0xE0), rd(0xE1)
        if hi is not None and lo is not None and ((hi << 8) | lo) != want:
            wr(0xE0, want >> 8)
            wr(0xE1, want & 0xFF)
            log(f"fuel gauge capacity set to {mah} mAh")


def read_rails():
    vals = {r: rd(r) for r in RAIL_VOLT_REGS + RAIL_EN_REGS}
    return None if None in vals.values() else vals


def save_snapshot(vals):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(SNAPSHOT, "w") as f:
        json.dump({hex(k): v for k, v in vals.items()}, f)


def load_snapshot():
    try:
        return {int(k, 16): v for k, v in json.load(open(SNAPSHOT)).items()}
    except (OSError, ValueError):
        return None


def rails_missing(cur, snap):
    """True if any rail enabled in the snapshot is now disabled."""
    return any(snap[r] & ~cur[r] for r in RAIL_EN_REGS)


def restore_rails(snap):
    for r in RAIL_VOLT_REGS + RAIL_EN_REGS:
        if rd(r) != snap[r]:
            wr(r, snap[r])


def sync_rails_at_start():
    """At service start the system has booted with a working display, so the
    current rail state is the reference - unless the PMIC already lost it."""
    cur, snap = read_rails(), load_snapshot()
    if cur is None:
        return False
    if snap and rails_missing(cur, snap):
        log("PMIC rails are off compared to saved snapshot; restoring")
        restore_rails(snap)
        return True
    save_snapshot(cur)
    return False


# ---------------------------------------------------------------- display
def graphical_session():
    """Return (user, env, kind) for the running desktop session, or None."""
    for comp in ("labwc", "wayfire", "sway", "Xorg", "Xwayland"):
        r = subprocess.run(["pgrep", "-o", "-x", comp], capture_output=True, text=True)
        if r.returncode != 0:
            continue
        pid = r.stdout.split()[0]
        uid = os.stat(f"/proc/{pid}").st_uid
        user = pwd.getpwuid(uid).pw_name
        env = dict(os.environ, XDG_RUNTIME_DIR=f"/run/user/{uid}")
        if comp.startswith("X") and comp != "Xwayland":
            env.update(DISPLAY=":0", XAUTHORITY=os.path.join(pwd.getpwuid(uid).pw_dir, ".Xauthority"))
            return user, env, "x11"
        socks = sorted(glob.glob(f"/run/user/{uid}/wayland-[0-9]"))
        if socks:
            env["WAYLAND_DISPLAY"] = os.path.basename(socks[0])
            return user, env, "wayland"
    return None


def reinit_screen():
    s = graphical_session()
    if not s:
        log("no graphical session found; skipping display re-init")
        return
    user, env, kind = s
    tool = "wlr-randr" if kind == "wayland" else "xrandr"
    run = lambda *a: subprocess.run(["runuser", "-u", user, "--", tool, *a], env=env,
                                    capture_output=True, text=True, timeout=10)
    out = run().stdout if kind == "wayland" else run("--query").stdout
    names = re.findall(r"^(DSI-\d+)", out, re.M)
    if not names:
        log(f"no DSI output found via {tool}")
        return
    for name in names:
        run("--output", name, "--off")
        time.sleep(1.5)
        run("--output", name, "--on" if kind == "wayland" else "--auto")
    log(f"display re-initialised ({', '.join(names)})")


# ---------------------------------------------------------------- actions
def notify(summary, body, urgency="normal"):
    """Desktop notification to the logged-in graphical user (best effort)."""
    log(f"notify: {summary} - {body}")
    s = graphical_session()
    if not s:
        return
    user, env, _ = s
    env = dict(env, DBUS_SESSION_BUS_ADDRESS=f"unix:path={env['XDG_RUNTIME_DIR']}/bus")
    try:
        subprocess.run(["runuser", "-u", user, "--", "notify-send", "-u", urgency, "-i", "battery-caution",
                        "-a", "uConsole power guard", summary, body],
                       env=env, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass


def warn_levels():
    try:
        return sorted({int(x) for x in CONF["WARN_PCT"].split(",") if x.strip()}, reverse=True)
    except ValueError:
        return []


def battery_pct():
    try:
        return int(open(f"{BAT}/capacity").read())
    except (OSError, ValueError, TypeError):
        return None


# `cpu-boost on` creates this flag: full CPU speed even on battery. /run is cleared at boot,
# so the battery cap always comes back after a restart.
BOOST_FLAG = "/run/uconsole-powerguard/full-speed"


def boost_on():
    return os.path.exists(BOOST_FLAG)


def set_cpu_cap(cap, reason=""):
    """cap=True: limit the CPU clock (on battery). cap=False: full speed."""
    cap_mhz = int(float(CONF["BATTERY_MAX_MHZ"]))
    if cap_mhz <= 0:
        return
    for pol in glob.glob("/sys/devices/system/cpu/cpufreq/policy*"):
        try:
            hw_min = int(open(f"{pol}/cpuinfo_min_freq").read())
            hw_max = int(open(f"{pol}/cpuinfo_max_freq").read())
            target = max(hw_min, min(hw_max, cap_mhz * 1000)) if cap else hw_max
            with open(f"{pol}/scaling_max_freq", "w") as f:
                f.write(str(target))
        except (OSError, ValueError) as e:
            log(f"CPU cap: {pol}: {e}")
            return
    log(f"CPU max clock {'capped to ' + str(cap_mhz) + ' MHz' if cap else 'full speed'} ({reason})")


def shutdown(reason):
    log(f"SHUTDOWN: {reason}")
    if DRYRUN:
        log("(DRYRUN=1: not shutting down)")
        return False
    subprocess.run(["wall", f"uconsole-powerguard: shutting down ({reason})"])
    os.sync()
    subprocess.run(["systemctl", "poweroff", "--force"])  # fast; still unmounts cleanly
    return True


def main():
    log(f"PMIC on i2c-{BUS}, battery={BAT}, ac={AC}, LOW_V={LOW_V} V, dryrun={DRYRUN}")
    apply_settings()
    if sync_rails_at_start():
        reinit_screen()
    wr(REG_IRQ_STATUS3, PEK_LONG)  # clear stale long-press flag
    pmic_lost_s = float(CONF["PMIC_LOST_S"])
    pmic_up, low_since, last_bat = True, None, 0.0
    gone_since, on_battery = None, False
    cap_state = None  # last CPU-cap state applied (None = not yet)
    warned, last_warn_check = set(), 0.0  # battery-% warnings already shown this discharge
    recent = []  # (t, V, A) battery samples from the last ~10 s
    while True:
        st = rd(REG_IRQ_STATUS3)
        now = time.monotonic()
        if st is None:
            if pmic_up:
                gone_since = now
                if recent:
                    vmin = min(r[1] for r in recent)
                    imax = max(-r[2] for r in recent)
                    last = recent[-1]
                    log(f"PMIC dropped out ({'on battery' if on_battery else 'on AC'}). "
                        f"Last 10 s: min {vmin:.3f} V, max draw {imax:.2f} A; "
                        f"last reading {last[1]:.3f} V {-last[2]:.2f} A")
                else:
                    log("PMIC not responding (its rails, incl. LCD, are off)")
            pmic_up = False
            if on_battery and pmic_lost_s > 0 and gone_since and now - gone_since >= pmic_lost_s:
                # The CM keeps running from the battery with the screen dark; it will
                # die uncleanly later. Stop cleanly now to protect the filesystem.
                if shutdown(f"PMIC gone {pmic_lost_s:.0f}s while on battery"):
                    return
                gone_since = None  # dry run: don't repeat every poll
        else:
            b = battery()
            if b:
                on_battery = b[1]
                boost = boost_on()
                want_cap = on_battery and not boost
                if want_cap != cap_state:
                    set_cpu_cap(want_cap, "on battery" if want_cap else
                                ("boost on, on battery" if on_battery else "on AC"))
                    cap_state = want_cap
                if not on_battery:
                    warned.clear()
                elif now - last_warn_check >= 10:
                    last_warn_check = now
                    pct, levels = battery_pct(), warn_levels()
                    due = [l for l in levels if pct is not None and pct <= l and l not in warned]
                    if due:
                        lvl = min(due)  # only the most urgent level reached
                        warned.update(l for l in levels if l >= lvl)
                        final = lvl == min(levels)
                        notify(f"Battery {pct}%",
                               "Plug in now: the uConsole may shut down at any moment." if final
                               else "Plug in soon: the uConsole may cut out under heavy load.",
                               "critical" if final else "normal")
                recent.append((now, b[0], b[2]))
                recent = [r for r in recent if now - r[0] <= 10]
            if not pmic_up:
                pmic_up, gone_since = True, None
                log("PMIC is back; restoring rails and settings")
                time.sleep(0.5)
                snap = load_snapshot()
                if snap:
                    restore_rails(snap)
                apply_settings()
                wr(REG_IRQ_STATUS3, PEK_LONG)
                reinit_screen()
                continue
            if st & PEK_LONG:
                wr(REG_IRQ_STATUS3, PEK_LONG)
                if shutdown("power button held"):
                    return
            if now - last_bat >= 2:
                last_bat = now
                if b and b[1] and b[0] < LOW_V:
                    low_since = low_since or now
                    if now - low_since >= LOW_HOLD_S:
                        if shutdown(f"battery {b[0]:.2f} V below {LOW_V} V for {LOW_HOLD_S:.0f}s"):
                            return
                else:
                    low_since = None
        time.sleep(POLL_S)


if __name__ == "__main__":
    main()
