# SwitchDeck

Performance optimization plugin for Steam on Nintendo Switch Lite (L4T Ubuntu).

## Features

- **Overclocking** — CPU, GPU, and RAM frequency control for Tegra X1+
- **Display** — Steam overlay quality (low/medium/high), UI scaling, FPS limiting via MangoHud
- **Gamescope** — install & configure Valve's nested compositor with FSR upscaling
- **Exclusive Mode** — console/kiosk mode: stop unnecessary services, launch Steam directly in Gamescope
- **Profiles** — save/load presets: Battery, Balanced, Performance, Turbo

## Requirements

- Nintendo Switch Lite (or any Tegra X1/X1+ device)
- Switchroot L4T Ubuntu (Linux for Tegra)
- Steam installed
- Decky Loader plugin manager

## Installation

```bash
# Clone into the decky plugins directory
git clone https://github.com/yourname/switchdeck.git \
  ~/homebrew/plugins/switchdeck

# Navigate to the plugin directory
cd ~/homebrew/plugins/switchdeck

# Install frontend dependencies
npm install

# Build the frontend
npm run build
```

## Quick Start

1. Install Decky Loader on your Steam Deck / Switch
2. Clone this repo to `~/homebrew/plugins/switchdeck/`
3. Run `npm install && npm run build`
4. Restart Steam, find SwitchDeck in the QAM plugins list

## Usage

### Basic Overclock

Open the Steam QAM (••• button), select **SwitchDeck → Overclock** tab.
Use the sliders to set CPU, GPU, and RAM frequencies, then click Apply.

### Exclusive Console Mode

Navigate to **Exclusive** tab, review the services list, toggle off
unnecessary ones. Click **Enable**. Steam will launch in a dedicated
Gamescope session — this disables the desktop compositor.

### Gamescope

The **Gamescope** tab lets you:
- Install the compositor (first run only)
- Set internal render resolution
- Enable FSR (FidelityFX Super Resolution)
- Generate the launch script

## Safety

This plugin writes to `/sys` — treat with care. Always review
profiles and safe limits before applying. Monitor temperatures.
In case of emergency, reboot.

## Credits

Built for the Switch homebrew community. PRs welcome.

## License

MIT — do whatever you want, just don't blame us.
