# Decay And Conquer Frontend

## Dashboard Themes

Shared color tokens and responsive dashboard styles live in `src/styles.css`.
Dark mode uses neutral graphite with electric-blue accents; light mode uses
white/gray surfaces with cobalt accents. Green/red are reserved for market
direction and amber for risk. Geist fonts are bundled locally.

The header theme selector persists in local storage. Chart colors are read
from the same tokens, so update the root theme before rendering charts.
