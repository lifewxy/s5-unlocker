![S5 Unlocker 3.2](s5_unlocker_v32_hero.png)

**[Open S5 Unlocker](https://rileydeacon.github.io/s5-unlocker/)** · **[Open AREA 14](https://rileydeacon.github.io/s5-unlocker/area14/)** · **[Plugins & Setup](https://rileydeacon.github.io/s5-unlocker/#customize)** · **[Help & FAQ](https://rileydeacon.github.io/s5-unlocker/#help)**

**S5 Unlocker** is a free, open-source WebUSB tool that unlocks hidden recording modes and camera tools on the **original Panasonic Lumix DC-S5 and DC-S5D (Firmware 2.9)**.

Key features include **6K Open Gate**, **3K Open Gate (24p–60p)**, **Full-Width CinemaScope**, **0% NR & Sharpening**, **1.65× & 1.25× Anamorphic De-Squeeze**, **400 Mbps ALL-I**, **unlimited recording time**, and optional **SD card plugins** — including **[AREA 14](https://rileydeacon.github.io/s5-unlocker/area14/)**, a browser-based 14-bit colour editor with live USB preview.

*S5 Unlocker is an unofficial open-source project, not affiliated with or endorsed by Panasonic. It supports only the original Lumix DC-S5 and DC-S5D on Firmware 2.9 and is provided as-is under the [MIT License](LICENSE) — use at your own risk.*

## How It Connects

S5 Unlocker connects to your camera in Service Mode over USB-C in Chrome or Edge on Mac, Windows, Linux, or Android. The web tool guides you through each step, including the one-time [Windows Zadig driver](https://rileydeacon.github.io/s5-unlocker/#faq-windows-zadig) or [Linux `udev` rule](https://rileydeacon.github.io/s5-unlocker/#faq-linux-udev).

**S5 Unlocker also works offline.** Download [S5-Unlocker-3.2.zip](https://rileydeacon.github.io/s5-unlocker/S5-Unlocker-3.2.zip), unzip it, and open `index.html` in desktop Chrome or Edge with no internet connection.

## Install Modes

**Temporary Mode** runs strictly in RAM without touching flash memory. Removing the battery resets the camera to stock.

**Always On Mode** installs a small helper in flash memory so your unlocked modes persist across battery swaps and SD card plugins load automatically. You can update or remove it anytime using S5 Unlocker.

## Feature List

| Feature | Details |
| --- | --- |
| **6K Open Gate**<br>*Full Sensor 3:2, 10-bit 4:2:0 HEVC* | Record in full 6K resolution or downsample in-camera to 4.6K, 4.2K, 3.84K, or 2.88K at 23.98p, 24.00p, or 25.00p with selectable bitrates (200, 150, 100, or 72 Mbps). |
| **3K Open Gate (24p–60p)**<br>*Full Sensor 3:2, 10-bit 4:2:0 HEVC* | Record the full 2880 × 1920 binned sensor with ~2× faster readout at 24.00p, 48.00p, or 59.94p (NTSC) or 25.00p or 50.00p (PAL) with selectable bitrates (200, 150, 100, or 72 Mbps). |
| **Unlimited Recording Time** | Removes Panasonic's fixed 30-minute recording timer across every mode (thermal protection still applies). |
| **0% Noise Reduction & Sharpening**<br>*V-Log + Global 3D NR* | Turn off V-Log noise reduction and sharpening (`0` = completely off; raise to +0.5 through +10 anytime for stock) and disable hardware 3D temporal NR globally for a more filmic texture. |
| **6K CinemaScope**<br>*Full Width 2.4:1, 10-bit 4:2:0 HEVC* | Record full-width widescreen (6K, 4K, 3.8K, or 2.88K) at 23.98p, 24.00p, or 25.00p with native 2.4:1 live-view letterboxing. |
| **CinemaScope High-FPS**<br>*Full Width 2.4:1, 10-bit 4:2:0 HEVC* | Record high-FPS widescreen at 48.00p (NTSC, 4096 × 1664) or 50.00p (PAL, 3840 × 1664) with selectable bitrates and live-view letterboxing. |
| **1.65× & 1.25× Anamorphic De-Squeeze**<br>*In-Camera Live View Display* | Unlocks Panasonic's built-in **1.65×** and **1.25×** anamorphic display de-squeeze options alongside the stock ratios. |
| **10-bit 4:2:2 1080p S&Q**<br>*NTSC Only* | Upgrades all 1080p 23.98p S&Q slow-motion modes to 10-bit 4:2:2 (*note: the menu still displays 8-bit 4:2:0*). |
| **ALL-I Recording**<br>*NTSC Only* | Record All-Intra C4K, 4K UHD, 4K 4:3 anamorphic (400 Mbps), and 1080p (200 Mbps). Modes above 200 Mbps require V60 or V90 cards for sustained recording. |
| **Additional Modes** | • True 24.00p C4K, 4K UHD, and 4K 4:3 anamorphic (150 Mbps 10-bit 4:2:2, NTSC)<br>• Super 35 4K UHD 48.00p (APS-C, 10-bit 4:2:0 HEVC)<br>• Force HDMI Output to 1080p |

*In PAL, CinemaScope 50p uses the **4K 50p** slot and CinemaScope 25p uses the **5.9K 25p** slot in the Rec Quality menu.*

## SD Plugins & AREA 14

With **Always On**, optional tools run from your SD card in volatile RAM with no camera reflash — remove the files anytime to return to stock. Insert the card before powering on, then **after each cold boot or battery swap**, open **Menu → Video → Rec Quality** once and return to standby to start the plugins.

* **AREA 14 (`AREA14.S5P`):** Shape custom 14-bit camera looks in the browser with **[AREA 14](https://rileydeacon.github.io/s5-unlocker/area14/)** — preview live on your S5 over USB-C, save looks to SD, or edit `.area14` and `.BIN` files offline in any browser.
* **Live Synchro Scan (`SYNCHRO.S5P`):** Fine-tune shutter frequency in ±0.1 Hz steps inside `ANGLE/ISO` mode with live adjustment while recording to eliminate lighting flicker.
* **Gyroflow Stabilization (`GYROFLOW.S5P`):** Automatically writes a synchronized `.gcsv` motion sidecar file next to each clip for Gyroflow stabilization in post.
* **ARIA Log (`ARIA.S5P`):** Adds ARIA Log in **My Photo Style 1** while keeping Panasonic's standard V-Log available.
* **1-Tap False Colour (`FALSECLR.S5P`):** Toggles a calibrated false colour exposure overlay on the LCD (`VLOG_FC.VLT` and `ARIA_FC.VLT` included) while keeping HDMI output and Playback clean.

**[Download the S5 Plugin Pack](https://rileydeacon.github.io/s5-unlocker/downloads/S5-Plugin-Pack.zip)** · **[SD Card Setup Guide](https://rileydeacon.github.io/s5-unlocker/downloads/)** · **[Browse the Plugin SDK](sdk/SDK.md)**

## Upgrading

Back up your SD card first.

* **From 3.1 or 3.1.1 (Always On):** No camera reinstall is needed — unzip the latest [S5 Plugin Pack](https://rileydeacon.github.io/s5-unlocker/downloads/S5-Plugin-Pack.zip) and replace `S5PLUG/S5UCORE.BIN` (plus `S5PLUG/ARIA.S5P` if upgrading from 3.1).
* **From 3.0 or earlier (Always On):** Switch to a factory video mode, wait for card activity to stop, power off, unplug USB-C, remove both SD cards, and pull the battery for 5 seconds. Reinsert the battery with empty card slots, boot into Service Mode, and choose **Update or change setup** in [S5 Unlocker](https://rileydeacon.github.io/s5-unlocker/).
* **Temporary Mode:** Simply run the current [S5 Unlocker](https://rileydeacon.github.io/s5-unlocker/) web tool again.

Need an earlier release? Browse [older installers](https://rileydeacon.github.io/s5-unlocker/versions.html) or [GitHub Releases](https://github.com/rileydeacon/s5-unlocker/releases).

## Shooting Tips & Quirks

* Not all mode icons update to match the unlocked format — open **Menu → Video → Rec Quality** and check the text detail below each mode.
* Any mode above 200 Mbps requires a V60 or V90 card for sustained recording.
* When recording at lower custom bitrates, the remaining-time counter still assumes 200 Mbps and will count down slower as you film.
* **Temporary Mode note:** Switch back to a factory video mode before removing the battery. If Rec Quality looks empty after a cold boot, enter live view, press **Q**, and pick a mode on the touchscreen (or run **Reset Rec Settings** in Setup).

### Rolling Shutter Speeds

| Mode | Readout |
| --- | ---: |
| **Open Gate 23.98p** | **30.9 ms** |
| **Open Gate True 24.00p / PAL 25p** | **26.5 ms** |
| **3K Open Gate 24.00p / 25.00p (PAL)** | **≈15.5 ms** |
| **3K Open Gate 48.00p** | **14.8 ms** |
| **3K Open Gate 50.00p (PAL)** | **12.8 ms** |
| **3K Open Gate 59.94p** | **12.4 ms** |
| **CinemaScope 23.98p / 24.00p / 25p** | **14.9–15.0 ms** |
| **CinemaScope High-FPS** *(48p / 50p)* | **15.0–15.5 ms** |

### BMCC 6K Matching LUTs

Matching S5 footage to a Blackmagic Cinema Camera 6K? John Druzbik ([johndruzbik.com](https://johndruzbik.com/blog/five-camera-color-matrix-remapping/)) created a free set of matching LUTs and camera comparisons.

## Open Source & Plugin SDK

The web installer ([docs/index.html](docs/index.html)) and [AREA 14](docs/area14/) are zero-build static files, C developers can compile custom `.S5P` plugins with the [Plugin SDK](sdk/SDK.md), and contributors can run the offline check suite (`python3 -B verify.py`) documented in [CONTRIBUTING.md](CONTRIBUTING.md).

## Credits & Links

Created by [Riley Deacon](https://rileydeacon.com). Special thanks to **John Druzbik** ([johndruzbik.com](https://johndruzbik.com)) for contributing to 0% Noise Reduction & Sharpening and **Shueib Dahir** for PAL testing.

[Open S5 Unlocker](https://rileydeacon.github.io/s5-unlocker/) · [Open AREA 14](https://rileydeacon.github.io/s5-unlocker/area14/) · [Plugins & Setup](https://rileydeacon.github.io/s5-unlocker/#customize) · [Help & FAQ](https://rileydeacon.github.io/s5-unlocker/#help) · [Report an issue](https://github.com/rileydeacon/s5-unlocker/issues) · [Security](SECURITY.md) · [MIT License](LICENSE) · [Notices](NOTICES.md) · [Leave a tip ↗](https://buy.stripe.com/5kQ7sMebI3HNfgSfFxgjC00)
