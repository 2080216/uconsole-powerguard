# uconsole-powerguard

Reliable **power-button shutdown** and **low-battery shutdown** for the ClockworkPi uConsole, plus automatic recovery from the "screen lit but black, have to pull the batteries" state.

## The problem

On some uConsole builds, the AXP22x PMIC's interrupt line never reaches the compute module. This was seen on a CM5 adapter: `/proc/interrupts` shows `axp20x-pek-dbf`/`dbr` stuck at 0–1. As a result:

- **Linux never sees the power button.** Pressing or holding it does nothing in software.
- **Holding it only triggers the PMIC's own hard-off.** That turns off the PMIC's rails, including the LCD, but **the compute module keeps running straight from the battery**. You're left with a lit but black screen and a device you can only reset by removing the batteries.
- **Low battery does the same thing.** When the voltage reaches the PMIC's under-voltage cutoff (`V_OFF`), the rails drop while the CM keeps running.
- **When the PMIC comes back** (after a short press), several LDO rails (ALDO1/2, DLDO2-4) are disabled and reset to default voltages. The kernel doesn't notice, so the panel stays dark.

## What this does

A small Python service (no dependencies beyond `i2c-tools`) that:

| Situation | Action |
|---|---|
| Power button held **~2.5 s** | Fast, clean `systemctl poweroff`, done while the PMIC is still alive, so power is actually cut. The button is detected by **polling the PMIC's IRQ status register** (`0x4A`, long-press flag) over I2C, so it works without the IRQ line. |
| Battery below **`LOW_V`** (default 3.10 V) for 30 s while discharging | Clean shutdown before the PMIC cutoff can strand the device. |
| PMIC drops out **on battery** (heavy load sag, e.g. add-on boards drawing 3+ A) | Logs the minimum voltage and peak current from the last 10 s, then shuts down cleanly after `PMIC_LOST_S`. Otherwise the CM keeps running blind and dies uncleanly minutes later, which can corrupt files. |
| PMIC power-cycled anyway (e.g. a 10 s hold) | Once it answers again (short press), it restores the rail registers saved at boot and re-initialises the DSI panel (`wlr-randr` or `xrandr` off/on). |
| Every start / PMIC return | Applies the PMIC settings: `V_OFF`, long-press time, hard-off time. |

The PMIC's own 10 s hard power-off is kept as a last resort.

## Install

```bash
git clone https://github.com/2080216/uconsole-powerguard
cd uconsole-powerguard
sudo ./install.sh                 # or: sudo ./install.sh --with-battlog
```

`--with-battlog` also installs a logger that writes battery voltage, current and % to `/var/log/battlog.csv` every 5 s. Each line is fsync'd, so after an unexpected power loss the last line before `# boot` shows the voltage at which the unit died. It's useful for tuning `LOW_V`.

**Test:** hold the power button for about 3 s and let go. The unit should shut down and the power LED should go off.

Logs: `journalctl -u uconsole-powerguard`

## CPU boost (full speed on battery)

On battery the guard caps the CPU at `BATTERY_MAX_MHZ`, because current spikes from a fast CPU sag the cells, which causes speaker static and power-chip cut-outs. When you need full power on battery, toggle it off:

```bash
cpu-boost            # toggle (also in the app menu as "CPU Boost", with a notification)
cpu-boost on|off     # set
cpu-boost status
```

**Taskbar button:** a lightning bolt in the panel tray, yellow when boost is on and grey when it's off. Left-click toggles; right-click opens a menu with ON/OFF and the current CPU speed. It starts at login (`/etc/xdg/autostart/cpu-boost-tray.desktop`, needs `python3-pyqt6`).

Boost always resets to off at boot (the flag lives in `/run`), so you can't forget it and drain the battery. On a low battery, boost makes static and cut-outs more likely.

## Extra: stop the speakers clicking

If the speakers click randomly, especially on battery, this is probably the cause: PipeWire suspends the PWM audio output after a few seconds of silence. While suspended, the output pins sit at fixed levels instead of mid-level (measured on CM5: left 0 V, right 3.3 V). Every suspend/resume makes the speaker amplifier pop.

The fix keeps the output open and streaming silence. It costs about 0.2% of one CPU core. Install it as your **normal user**, without sudo:

```bash
extras/speaker-noclick/install.sh      # undo: extras/speaker-noclick/uninstall.sh
```

It adds a WirePlumber rule (`session.suspend-timeout-seconds = 0` for the onboard PWM audio sink) and a small user service that opens the output once at login. It needs PipeWire with WirePlumber ≥ 0.5. It's tested on CM5 (RP1 audio); the CM4 (`bcm2835_audio`) rule is included but untested.

**No sound at all, and the volume menu shows "Dummy Output"?** Then another program has opened the sound card directly, ahead of PipeWire. Check with `sudo fuser -v /dev/snd/*`: only `pipewire` should be listed. A common culprit is **fluidsynth**. Debian enables its user service automatically when it's installed as a dependency (for example by RetroPie's ScummVM), and from the next boot it holds the speaker. ScummVM doesn't need the service, so turn it off:

```bash
systemctl --user disable --now fluidsynth && systemctl --user mask fluidsynth
systemctl --user restart wireplumber
```

The installer warns if it finds this. Also tested with ClockworkPi's `clockworkpi-audio` 1.3 update (its headphone/speaker switch service), where the speaker sink is named `alsa_output.platform-rp1_audio_out_simple_card_0.stereo-fallback`, which the rule still matches.

## Extra: aircraft map that follows your GPS

For an RTL-SDR (e.g. the HackerGadgets AIO v2 board) plus a GPS on gpsd. It's a live ADS-B map ([readsb](https://github.com/wiedehopf/readsb) + [tar1090](https://github.com/wiedehopf/tar1090)) where your receiver marker and range rings move with you.

```bash
sudo extras/aircraft-map/install.sh                         # undo: sudo extras/aircraft-map/uninstall.sh
sudo extras/aircraft-map/install.sh --disable-readsb-boot   # also stop readsb grabbing the SDR at boot
```

- **readsb** gets `--net-connector 127.0.0.1,2947,gpsd_in`, so it reads the receiver position from gpsd and writes `gpsd.json`.
- **tar1090**'s `config.js` gets a small poller that moves the receiver marker when you've moved more than about 5 m. The block is marked so the uninstaller can remove it, and tar1090 keeps `config.js` across its own updates.
- **An "Aircraft Map" menu entry** powers the AIO SDR rail (if `aiov2_ctl` is present), starts readsb and opens the map centred on you (`?lockDotCentered`). It stops readsb when you close the window. It refuses to start while SDR++/Gqrx/CubicSDR are open, because only one program can use an RTL-SDR at a time.

**Why `--disable-readsb-boot`:** a readsb that is always running holds the RTL-SDR, so SDR++ etc. show an empty spectrum (`usb_claim_interface error -6`). With this option, readsb only runs while the map is open.

It needs wiedehopf's readsb and tar1090 installed first; the installer says how. tar1090 can be installed while readsb is stopped: `sudo bash install.sh /run/readsb`.

## Extra: trackball press = left click

The uConsole trackball press sends a **middle click** (HID button 3), which pastes the selection or opens links in a new tab. This udev hwdb rule remaps it to **left click** for the uConsole keyboard only (USB `feed:0000`). It works in every app, applies immediately and survives reboots. The trade-off is that there's no middle click.

```bash
sudo extras/trackball-left-click/install.sh      # undo: sudo extras/trackball-left-click/uninstall.sh
```

## Configuration

`/etc/default/uconsole-powerguard`, then `sudo systemctl restart uconsole-powerguard`.

| Key | Default | Meaning |
|---|---|---|
| `LOW_V` | 3.10 | Shutdown voltage, measured **under load** |
| `LOW_HOLD_S` | 30 | How long it must stay below `LOW_V` |
| `BATTERY_MAH` | 0 | Fuel-gauge capacity (mAh). Set it to the mAh your battery actually delivers from 100% to the guard's shutdown under your usual load, so 0% means empty. The chip rated 6,700 mAh cells, but only ~4,600 mAh was usable at ~1.75 A before the voltage sag cut out. `0` = leave the chip's value |
| `PMIC_VOFF` | 3.0 | PMIC hard cutoff (2.6–3.3 V). **Keep it below `LOW_V`** |
| `LONG_PRESS_S` | 2.5 | Hold time that triggers shutdown (1 / 1.5 / 2 / 2.5) |
| `HARD_OFF_S` | 10 | PMIC hard-off hold time (4 / 6 / 8 / 10) |
| `BATTERY_MAX_MHZ` | 1500 | On battery: cap the CPU clock to cut current spikes, which cause voltage sag, speaker static and PMIC dropouts. Full speed returns on AC. `0` = no cap |
| `WARN_PCT` | 35,30 | On battery: desktop notification (`notify-send`) when the battery % reaches each level; the lowest is marked critical |
| `PMIC_LOST_S` | 15 | On battery: clean shutdown if the PMIC drops out (dark screen) and stays gone this long. `0` = never |
| `DRYRUN` | 0 | `1` = log instead of shutting down |

uConsole batteries sag a lot under load (about 0.3 V at 2.5 A on a full charge). If the unit shuts down with charge still left, lower `LOW_V`. If you still get black screens, raise both values.

## Compatibility

- **Tested on:** uConsole with **CM5** (AXP221/223 at I2C `0x34`), Raspberry Pi OS with labwc (Wayland), kernel 7.x.
- **Should work on:** other compute modules using the same AXP22x PMIC. The I2C bus, battery supply and DSI output are auto-detected. If your build already delivers PMIC button events to Linux, this is harmless; logind still handles the key as before.
- **Rail restore:** uses a snapshot taken at service start, when the display is known to be working. It is stored in `/var/lib/uconsole-powerguard/pmic-rails.json`. DCDC voltages are never written.

Please open an issue with your module, OS and `journalctl -u uconsole-powerguard` output if it misbehaves.

## Uninstall

```bash
sudo ./uninstall.sh
```

## PMIC register notes (AXP22x)

| Reg | Use here |
|---|---|
| `0x10`, `0x12`, `0x13` | Rail enables (restored after a PMIC power-cycle) |
| `0x15`–`0x1C`, `0x28`–`0x2A` | LDO voltages (restored) |
| `0x31` bits 2:0 | `V_OFF` = 2.6 V + 0.1 V × n |
| `0x36` | 5:4 long-press time, 3 hard-off enable, 1:0 hard-off time |
| `0x4A` bit 0 | Long-press IRQ status (polled, write 1 to clear) |

## License

MIT
