![S5 Unlocker 3.1.1](s5_unlocker_v31_hero_aaf6400b.png)

**[Open S5 Unlocker](https://rileydeacon.github.io/s5-unlocker/)** · **[Open AREA 14](https://rileydeacon.github.io/s5-unlocker/area14/)** · [Help & FAQ](https://rileydeacon.github.io/s5-unlocker/#help) · [Leave a tip ↗](https://buy.stripe.com/5kQ7sMebI3HNfgSfFxgjC00)

**S5 Unlocker** is a free, open-source browser tool for the **Panasonic Lumix DC-S5 and DC-S5D (Firmware 2.9)**. It unlocks 6K and 3K Open Gate, full-width CinemaScope, 0% noise reduction & sharpening, unlimited recording time, and an open SD plugin ecosystem — including [AREA 14](https://rileydeacon.github.io/s5-unlocker/area14/), a browser-based 14-bit colour editor with live camera preview.

*Independent community project, not affiliated with or endorsed by Panasonic. Provided as-is under the [MIT License](LICENSE) — use at your own risk.*

## Getting started

1. [Open S5 Unlocker](https://rileydeacon.github.io/s5-unlocker/) in Chrome or Edge (Mac, Windows, Linux, or Android).
2. Put your camera in Service Mode and connect a USB-C data cable — the web tool walks you through each step.
3. Pick **Temporary** or **Always On**, then choose the recording modes you want.

| Mode | How it works |
| --- | --- |
| **Temporary** | Runs in RAM only without touching flash. Removing the battery resets the camera to stock. |
| **Always On** | Installs a small helper in flash so your modes persist across battery swaps and SD plugins work automatically. Removable anytime in the web tool. |

- **Windows & Linux:** Windows needs a one-time Zadig WinUSB driver for Service Mode (`04DA 2370`); Linux needs a one-time `udev` rule. See [Windows setup](https://rileydeacon.github.io/s5-unlocker/#faq-windows-zadig) or [Linux setup](https://rileydeacon.github.io/s5-unlocker/#faq-linux-udev).
- **Offline use:** [Download S5 Unlocker 3.1.1](https://rileydeacon.github.io/s5-unlocker/S5-Unlocker-3.1.1.zip), unzip it, and open `index.html` in desktop Chrome or Edge.

## What it unlocks

| Feature | Details |
| --- | --- |
| **6K Open Gate** | Full 3:2 sensor (6K, 4.6K, 4.2K, 3.84K, or 2.88K) at 23.98p, 24p, or 25p · 10-bit 4:2:0 HEVC at 72–200 Mbps. |
| **3K Open Gate** | Full 3:2 sensor (2880 × 1920, 2×2 binned, ~2× faster rolling shutter) at 24p, 48p, or 59.94p (NTSC) / 25p or 50p (PAL) · 72–200 Mbps. |
| **CinemaScope (2.4:1)** | Full-width 6K, 4K, 3.8K, or 2.88K at 23.98p–25p, plus High-FPS 48p (4096 × 1664) / 50p (3840 × 1664), with live-view letterboxing. |
| **0% NR & Sharpening** | Disables temporal 3D noise reduction globally, and lets V-Log NR & sharpening drop to true `0` (raise to `+0.5..+10` for stock). |
| **ALL-I & True 24p (NTSC)** | 400 Mbps All-Intra C4K, 4K UHD, and 4:3 anamorphic (200 Mbps 1080p), plus 150 Mbps 10-bit 4:2:2 True 24p. |
| **1080p S&Q & Super 35** | Upgrades 1080p 23.98p S&Q modes to 10-bit 4:2:2 (NTSC; menu still shows 8-bit) and adds Super 35 4K UHD 48p. |
| **Monitoring & Unlimited Time** | Adds 1.65× and 1.25× anamorphic de-squeeze, optional 1080p forced HDMI, and removes the 30-minute limit (thermal protection still applies). |

*In PAL, CinemaScope 50p uses the **4K 50p** slot and CinemaScope 25p uses the **5.9K 25p** slot.*

## Camera plugins & AREA 14

Plugins run on **Always On** using the free [S5 Plugin Pack](https://rileydeacon.github.io/s5-unlocker/downloads/S5-Plugin-Pack.zip) (versioned independently from the unlocker installer). Follow the [SD card setup guide](https://rileydeacon.github.io/s5-unlocker/downloads/) for installation and controls.

Insert the plugin card before powering on. **After each cold boot or battery swap**, open **Menu → Video → Rec Quality** once and return to standby to start the plugins.

| Plugin | What it does |
| --- | --- |
| **Synchro Scan** | Fine-tune shutter frequency in 0.1 Hz steps to eliminate flicker. |
| **Gyroflow** | Record synchronized `.gcsv` motion logs alongside clips for stabilization in post. |
| **ARIA Log** | Adds ARIA Log in My Photo Style 1 while keeping standard V-Log available. |
| **False Colour** | On-LCD exposure overlay using the included `VLOG_FC.VLT` and `ARIA_FC.VLT` monitoring LUTs. |
| **AREA 14** | 14-bit in-camera look engine paired with [AREA 14](https://rileydeacon.github.io/s5-unlocker/area14/) — edit `.area14`/`.BIN` looks offline in any browser, or connect over WebUSB in Chrome/Edge (desktop or Android) for live preview and saving to SD. |

## Upgrading

Back up your SD card first.

- **From 3.1 or earlier 3.1.1 packs (Always On):** Download the latest [S5 Plugin Pack](https://rileydeacon.github.io/s5-unlocker/downloads/S5-Plugin-Pack.zip) and replace `S5UCORE.BIN` (and `ARIA.S5P` if coming from 3.1) in `S5PLUG`. No camera reinstall needed.
- **From 3.0 or earlier (Always On):** Switch to a factory video mode, wait for card activity to stop, power off, unplug USB-C, remove both SD cards, and pull the battery for 5 seconds. Reinsert the battery with both slots empty, boot into Service Mode, open [S5 Unlocker](https://rileydeacon.github.io/s5-unlocker/), and choose **Update or change setup**.
- **Temporary installs:** Just run the current web tool again.

Need a previous release? Browse [older installers](https://rileydeacon.github.io/s5-unlocker/versions.html) or [GitHub Releases](https://github.com/rileydeacon/s5-unlocker/releases).

## Shooting tips

- **Check the text below each mode** in **Menu → Video → Rec Quality** — some menu icons still display the original format.
- **Use a V60 or V90 card** for sustained recording above 200 Mbps.
- **Remaining recording time** assumes 200 Mbps, so it ticks down slower at lower bitrates.
- **Temporary mode recovery:** Switch back to a factory video mode before pulling the battery. If Rec Quality looks empty afterward, enter live view, press **Q**, and pick a mode on the touchscreen (or run **Reset Rec Settings** in Setup).

<details>
<summary>Rolling shutter readout times</summary>

| Mode | Readout |
| --- | ---: |
| Open Gate 23.98p | 30.9 ms |
| Open Gate True 24.00p / PAL 25p | 26.5 ms |
| 3K Open Gate 24.00p / 25.00p (PAL) | ≈15.5 ms |
| 3K Open Gate 48.00p | 14.8 ms |
| 3K Open Gate 50.00p (PAL) | 12.8 ms |
| 3K Open Gate 59.94p | 12.4 ms |
| CinemaScope 23.98p / 24.00p / 25p | 14.9–15.0 ms |
| CinemaScope High-FPS (48p / 50p) | 15.0–15.5 ms |

</details>

Matching S5 footage to a Blackmagic Cinema Camera 6K? See John Druzbik’s [free matching LUTs and comparisons](https://johndruzbik.com/blog/five-camera-color-matrix-remapping/).

## For developers

- **Web tools:** [docs/index.html](docs/index.html) (installer) and [docs/area14/](docs/area14/) (AREA 14) are plain static files with zero build step.
- **Camera plugins & SDK:** Build `.S5P` plugins on macOS, Linux, or Windows using the [Plugin SDK](sdk/SDK.md), or publish independent plugins in the [community directory](community/).
- **Contributing & tests:** Read [CONTRIBUTING.md](CONTRIBUTING.md) to run the offline verification suite (`python3 -B verify.py`). *(Historical LIMAT and `cinename` studies are preserved under tag [`v3.1.1-labs-archive`](https://github.com/rileydeacon/s5-unlocker/tree/v3.1.1-labs-archive/labs).)*

## Credits

Created by [Riley Deacon](https://rileydeacon.com). Thanks to John Druzbik for 0% noise reduction & sharpening, and Shueib Dahir for PAL testing.

[Open S5 Unlocker](https://rileydeacon.github.io/s5-unlocker/) · [AREA 14](https://rileydeacon.github.io/s5-unlocker/area14/) · [Help & FAQ](https://rileydeacon.github.io/s5-unlocker/#help) · [Report an issue](https://github.com/rileydeacon/s5-unlocker/issues) · [Security](SECURITY.md) · [MIT License](LICENSE) · [Notices](NOTICES.md)
