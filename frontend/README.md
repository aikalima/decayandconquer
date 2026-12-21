# Decay And Conquer Frontend

## Dashboard Themes

Shared color tokens and responsive dashboard styles live in `src/styles.css`.
Dark mode uses neutral graphite with electric-blue accents; light mode uses
white/gray surfaces with cobalt accents. Green/red are reserved for market
direction and amber for risk. Geist fonts are bundled locally.

The header theme selector persists in local storage. Chart colors are read
from the same tokens, so update the root theme before rendering charts.

## UI Checks

From this directory:

```sh
npm run test:ui
npm run build
```

Tests use deterministic API fixtures, never paid providers. They cover both
themes at 320, 375, 768 and 1440 pixels, table interactions, candidate details,
Dacey, chart pixels after a theme switch, and timeline dates across DST.
The runner reuses the local frontend on port 6161 or starts it when needed.
Set `PLAYWRIGHT_EXECUTABLE_PATH` to reuse an existing Chromium installation.
