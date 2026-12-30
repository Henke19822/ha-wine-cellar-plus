# Wine Cellar Plus 0.1.3 — preview

This fork preserves Niklas Schwarz's work under Apache-2.0. It is not a production release yet. Original installation is unaffected.

## Setup

1. Install the separate Wine Cellar Plus app from the preview repository URL `https://github.com/Henke19822/ha-wine-cellar-plus#plus-v0.1`. Existing preview installations can update without reinstalling; back up first.
2. Start the app. A new empty database is initialized with Swedish country/currency and storage locations. Set the UI language to Swedish in Appearance if necessary.
3. For fully automatic web identification, create an OpenAI API key in your own API account (API billing is separate from ChatGPT Plus). Do not share the key in GitHub or chat. In the app Configuration, enter `openai_lookup_key`, select an available image-input and web-search compatible Responses API model with `openai_lookup_model`, set `web_lookup: true`, save and restart. The preview default model is configurable; your API account must have access to it. Verify the first lookup before relying on it. If you have an existing Gemini or Claude label-reading setup it still works with its respective key; the OpenAI key takes precedence. Without cloud keys, on-device OCR and local catalogue search still work.
4. Register a bottle: Add wine → Identify wine. Type its name, Systembolaget article number/link, or take an identification photo. Confirm the right result, vintage and size. Add bottle count and location and save. An unknown year differs from explicit NV. Missing or conflicting values require your review. The product photo is separate from the identification photo.
5. For Home Assistant sensors: app menu → Alerts / Home Assistant sensors → switch on and save. Requires working MQTT broker and Home Assistant MQTT integration. The app publishes summary sensors and one additional sensor for each stocked wine record. The sensor state is the count, with producer, wine, vintage, format, country, grapes, locations, drinking status, value, and available tasting data in attributes. Entity IDs are proposed as `sensor.wine_cellar_plus_wine_123` (HA can assign a different ID). The MQTT namespace is separate from the original. Existing HA MCP can read exposed sensors if authorized; no new MCP needed.

## Storage

| Default place | Capacity |
|---|---|
| Displayhylla | 6 bottles, enforced |
| Hylla 2–5 | 20 bottles suggested per shelf, may exceed |

Change capacities in Storage places. Move individual bottles with existing Move functionality. In Storage places, choose Swap bottles to exchange one bottle between different shelves, even if both are full. All stock changes roll back on capacity errors; swaps record two zero-delta movement events. The five default shelves are seeded only once on an empty database.

## Open bottles and overview

Use Drink in the navigation (or tap a wine and Open one). All stocked wines are listed, including wines without drinking windows; ready/urgent wines are first. Choose the shelf if multiple locations contain the wine, then log an opened bottle with optional tasting note/rating, or remove one without counting it as consumed. Zero stock retains the wine and history. Stats shows colour, grape, country, region, vintage, places and value; grape blends count once against each named grape, not as fractional bottles.

The new MQTT summary sensors can populate a standard HA Entities card (check actual entity IDs in your installation):

```yaml
type: entities
title: Vinkällare
entities:
  - entity: sensor.wine_cellar_plus_bottles
    name: Flaskor
  - entity: sensor.wine_cellar_plus_red
    name: Rött
  - entity: sensor.wine_cellar_plus_white
    name: Vitt
  - entity: sensor.wine_cellar_plus_rose
    name: Rosé
  - entity: sensor.wine_cellar_plus_sparkling
    name: Mousserande
  - entity: sensor.wine_cellar_plus_value
    name: Uppskattat värde
```

Sparkling is a style, included in its corresponding colour as well; do not add it to the colour totals. The bottle-count sensor has a `by_grape` attribute (up to 30 named grapes, ordered by bottle count). A standard Markdown card can render that list, or use the existing Stats view for details. No extra HACS card is necessary.

## Critic scores and drinking windows

New lookup candidates may include original 100-point critic scores and an explicitly published full drinking interval for the exact vintage. A separate cited link is required for every assessment. No conversion of other scales, guessed years, copied tasting notes, or automatic searches of Wine-Searcher/CellarTracker. The latest stored native 100-point critic score and its source are shown on the wine card; the existing reviews section retains individual review sources and original scores. For a registered wine, open Scores and reviews → Search scores and drinking window (AI), inspect the suggested links and save. This may incur an additional search charge, does not alter stock, does not overwrite existing drinking windows, and avoids duplicate identical reviews.

Manually enter a drinking window and optional HTTPS source link in Edit, or enter a score with a source and original scale in Scores and reviews. The Wine-Searcher link opens in the browser; it is never scraped. Wine-Searcher's separate licensed API is not required or connected. In Alerts and sensors, enable the weekly reminder, choose day/time and optionally the HA notify service. The digest includes bottles with a window ending this year or already past, not all wines that are ready. The window is a quality recommendation, not an expiry date. The new fields survive backups and are published via per-wine MQTT attributes.

## Catalogue and source policy

No direct connection to Systembolaget's internal endpoints; the old community price mirror is disabled, as availability, currency and vintage may be stale and automated access requires permission. A Systembolaget product URL is parsed locally; no request is sent to Systembolaget. To retrieve exact Systembolaget-specific product fields (article ID, current price, vintage, etc.), use a catalogue from a source that you are authorized to import. Without such a catalogue the name from the link can be searched against producer/importer documentation, but an article-only search may yield no result. There is no bundled official catalogue/API access in this preview.

Import/export → Import permitted wine catalogue (JSON). The selected file must have `products` and may have `sourceName`, `asOf`. Example is fictional:

```json
{
  "sourceName": "Authorized example catalogue",
  "asOf": "2026-12-30",
  "products": [
    {
      "producer": "Example Estate",
      "name": "Example Reserve",
      "article": "123401",
      "vintage": 2020,
      "volume": 750,
      "color": "Red",
      "style": "Dry",
      "country": "France",
      "region": "Example Region",
      "varietal": "Syrah",
      "abv": 13.5,
      "taste": "Dark fruit and pepper",
      "usage": "Roasted meat",
      "price": 149,
      "sourceUrl": "https://example.com/wine"
    }
  ]
}
```

Catalogue import replaces the catalogue, never the cellar. Max request size 8 MiB / 50,000 rows. The uploaded dataset is stored locally, not bundled or committed. It is included in the normal HA app data backup; standalone cellar JSON exports include selected wine metadata, not the whole imported catalogue. Price suggestions do not overwrite actual purchase price.

Web lookup sends the wine identity and observed vintage/format to OpenAI. It requests producer/importer/distributor sources and blocks Systembolaget, Vivino, Wine-Searcher and CellarTracker. The provider's returned links are checked against actual search citations/results. AI suggestions are not independently validated facts. Unknown values stay blank; a source link may be for a family of vintages, so verify your exact bottle. Local matches skip paid searches by default; explicitly broaden to the web if necessary. Nonempty web lookup results are cached locally for 30 days (up to 200 query keys including vintage, volume and model); image suggestions are cached in memory for an hour. At most 25 noncached web requests (including image searches) per rolling day per process; limit resets on restart. The search context and number of web tool calls are capped (three for identification and one for image suggestions). Actual charges vary by model and search; review provider usage. The app logs model, token usage and web tool call count, without the API key or query. Provider-side usage controls are recommended. Label reading sends the label image to the selected cloud provider (or stays in browser for local OCR); image recognition and search can incur separate costs.

Automatic presentation images first reuse existing photos of the same wine and known bottle format, then search Open Food Facts when a match exists (CC BY-SA attribution). For pictures only, the same cuvée from another vintage is acceptable; exact vintage is preferred when available. This never changes the wine metadata. Previously negative free matches are retried once on upgrade. The photo taken to identify a label is not used as the stored product photo. If a good product image is unavailable, the wine shows a placeholder. Tap the placeholder and choose Search product pictures (AI) to request an explicit, potentially billable image search, using a broader producer/cuvée search with up to 10 image results and supporting text in one web tool call. A checkbox in Add wine can start this paid search after saving, but is off by default. Review the actual results, which may represent another vintage, and check the source. Results and count diagnostics identify empty, filtered and unusable results; related source pages are offered even if no valid picture is found. If a direct photo cannot be previewed, the returned thumbnail is tried when permitted. Save only after confirming the picture and permission to use it. If previews fail, open the wine source or use the Google Images browser link and upload an authorized picture. Google Images is not accessed programmatically and no separate AI provider is used. Only direct public HTTPS image URLs (JPEG/PNG/WebP, up to 3 MiB, IPv4, no redirects) can be previewed; the provider may not return a usable picture for every wine. OFF images may be user-contributed rather than studio product shots. No additional paid image search is triggered silently.

## Development and verification

Run locally with Python 3, `DB_TYPE=sqlite SQLITE_PATH=/tmp/wine-plus.db WINE_CELLAR_PLUS=1 AUTO_IMAGES=0 AUTO_PRICES=0 python3 wine_cellar/app/server.py`. Open http://localhost:8099 (local testing only).

- `python3 test_api.py`: upstream regression set, including data backup/restore.
- `python3 test_plus.py`: Plus seed, rollback, swap, sourced candidate lookup, ambiguous year/size, unknown vs NV, MQTT payload and cleanup; local/cache behavior, image result and network safety, open/remove, summary counts, and MQTT payload and cleanup; mocked API response, no real key.
- `python3 test_ui.py`: upstream Playwright browser checks; requires Chromium.
- `python3 test_plus_ui.py`: Plus browser flow; requires Chromium.

The owner successfully tested wine identification in 0.1.0. The new image search, assessments, cost limits and MQTT dashboard additions have not been tested against a live Home Assistant or paid OpenAI API. Test before using for your only inventory copy. PostgreSQL compatibility of the Plus additions has not been integration-tested; the normal HA app uses SQLite. If MQTT is enabled and publishing fails, retained data may be stale; active wine sensors expire after four minutes without updates. Disable sensors before uninstalling to remove retained Discovery topics. Exclude individual sensors from Recorder if desired.

Upstream LICENSE/NOTICE and authorship are retained. Do not commit credentials, private cellar data, or restricted catalogue files.
