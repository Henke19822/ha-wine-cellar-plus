# Wine Cellar Plus 0.1.6 — preview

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

New lookup candidates may include explicitly published ratings on original 5-, 10-, 20- or 100-point scales and an explicitly published full drinking interval for the exact vintage. A separate retrieved link, explicit reviewed vintage and short numeric score representation are required for every web review suggestion. Searches prioritize public critic/magazine pages (including Vinlocus and Wine Enthusiast), winery/importer and authorized retailer pages; no scraping, copied tasting notes, bypassing access controls or searches of Wine-Searcher/CellarTracker/Vivino. The AI only proposes sourced scores: a retrieved link and extracted number are not independent verification. When the exact wine is selected, cited scores are imported automatically. New web windows also require the specific vintage and the printed year range; conflicting ratings from the same source and conflicting windows are not automatically imported. Extracted values are not independently fact-checked; use the source links to correct them if needed. If nothing is found, leave the score blank.

Scores retain original scale and attribution. Similar syndicated reviews from the same named critic/community source are only imported once. The app computes the normalized value deterministically as score × 100 / maximum; it does not pretend scales are qualitatively equivalent. Critics and community scores are summarized separately; the card shows the critic average and flags converted scores. By default a new wine is saved immediately and one background web lookup fills missing scores or windows. If both were found during identification, no additional paid search is needed. Uncheck the add-wine option to avoid the extra lookup. Adding more bottles of an existing wine does not repeat the search; existing wines are not bulk-enriched on upgrade. For a registered wine, manually open Scores and reviews → Search scores and drinking window (AI), inspect links and save. This may incur a separate web-search charge. A sourced drinking window may replace an AI estimate but never a manual/sourced window.

**Estimated drinking windows through Home Assistant:** app option `window_ai_entity` defaults to `ai_task.google_ai_task`. Change to a different existing `ai_task.*` entity or leave empty to disable. The app uses the existing Supervisor Core proxy permission and the HA `ai_task.generate_data` action, not an extra cloud API key. Only wine identity, observed vintage, style, grapes, region, appellation, bottle size and language are sent to the configured task entity; no notes, photos, inventory or tokens are sent to the model. The checked add-wine option first searches published sources, then estimates a window only if still missing; uncheck it to avoid additional web and AI requests. Background lookups are bounded and are not retried automatically after a restart or failure. Existing wines without a window have a manual **Estimate and save drinking window (HA AI)** button. Valid start/end years and a short rationale are saved with AI provenance. No AI task score is accepted, guessed years are always marked as estimates, and missing/unknown vintage or incomplete/invalid answers remain blank. A manual edit clears the estimate marker; correcting wine identity clears obsolete estimate dates. There is a per-process limit of 25 estimate calls per rolling day, and no silent fall back to another provider. Google Gemini cost depends on the HA integration's own API plan and rate limits. An estimate is not a guarantee of bottle condition.

Manually enter a drinking window and optional HTTPS source link in Edit, or enter a score with a source and original scale in Scores and reviews. The Wine-Searcher link opens in the browser; it is never scraped. Wine-Searcher's separate licensed API is not required or connected. In Alerts and sensors, enable the weekly reminder, choose day/time and optionally the HA notify service. The digest includes bottles with a window ending this year or already past, not all wines that are ready, and labels AI-estimated windows. The window is a quality recommendation, not an expiry date. The new fields survive Home Assistant and app JSON backups and are included in per-wine MQTT attributes.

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

Web lookup sends the wine identity and observed vintage/format to OpenAI. It requests producer/importer/distributor sources and blocks Systembolaget, Vivino, Wine-Searcher and CellarTracker. The provider's returned links are checked against actual search citations/results. AI suggestions are not independently validated facts. Unknown values stay blank; a source link may be for a family of vintages, so verify your exact bottle. Local matches skip paid searches by default; explicitly broaden to the web if necessary. Nonempty web lookup results are cached locally for 30 days (up to 200 query keys including vintage, volume and model); OpenAI image suggestions are cached in memory for an hour; Brave results are only held temporarily for preview. At most 25 noncached web requests (including image searches) per rolling day per process; limit resets on restart. The search context and number of web tool calls are capped (three for identification and one for image suggestions). Actual charges vary by model and search; review provider usage. The app logs model, token usage and web tool call count, without the API key or query. Provider-side usage controls are recommended. Label reading sends the label image to the selected cloud provider (or stays in browser for local OCR); image recognition and search can incur separate costs.

Automatic presentation images first reuse existing photos of the same wine and known bottle format, then search Open Food Facts when enabled (CC BY-SA attribution). For pictures only, the same cuvée from another vintage is acceptable; exact vintage is preferred when available. This never changes the wine metadata. The identification photo is not stored as the product photo. If no image is found, the checkbox in Add wine is now checked by default and starts an image search after saving. Uncheck it to avoid a potentially billable image request. The app skips the automatic API request if a saved or locally reusable picture is available, or if the enabled free database finds one. A manually removed photo is respected. Manual picture search is still available.

**Optional dedicated image search:** create your own Brave Search API key at https://api-dashboard.search.brave.com/, select a plan that includes Image Search and review its pricing/terms. Enter the key in the HA app configuration option `brave_image_key`, save and restart. With this key, image searches go to Brave instead of OpenAI, without a silent fallback or double charge. Wine identification, assessments and label recognition do not change. Only producer, cuvée and appellation are included in the image query; vintage is not required. The app requests 30 image results and offers up to 10 usable links. Brave results are temporary suggestions (ten-minute preview tokens; no result cache or proxy thumbnails saved). A selected original photo is downloaded directly from the third-party source and may only be retained when you have permission to use it; API search-result URLs are not retained. If the key is empty, the existing OpenAI web image route remains available when enabled. No key is exposed to the UI or stored in GitHub.

Review previews and source pages before saving. Diagnostics show the actual provider, raw images and usable suggestions. If no image can be obtained, use the Google Images browser link or a wine source and upload a permitted image. Google Images is not accessed programmatically. Only direct public HTTPS image URLs (JPEG/PNG/WebP, up to 3 MiB, IPv4, no redirects) can be previewed; not every wine or image host is supported. Image searches share the app's per-process daily web request limit; provider-side charges and limits may differ. Brave's live API is not yet verified with a real key.

## Development and verification

Run locally with Python 3, `DB_TYPE=sqlite SQLITE_PATH=/tmp/wine-plus.db WINE_CELLAR_PLUS=1 AUTO_IMAGES=0 AUTO_PRICES=0 python3 wine_cellar/app/server.py`. Open http://localhost:8099 (local testing only).

- `python3 test_api.py`: upstream regression set, including data backup/restore.
- `python3 test_plus.py`: Plus seed, rollback, swap, sourced candidate lookup, ambiguous year/size, unknown vs NV, MQTT payload and cleanup; local/cache behavior, image result and network safety, open/remove, summary counts, and MQTT payload and cleanup; mocked API response, no real key.
- `python3 test_ui.py`: upstream Playwright browser checks; requires Chromium.
- `python3 test_plus_ui.py`: Plus browser flow; requires Chromium.

The owner successfully tested wine identification in 0.1.0. The expanded score search and HA AI-task call have been tested using simulated responses and a SQLite migration/restore; they have not been live-tested against the owner’s configured providers. Test before using for your only inventory copy. PostgreSQL compatibility of the Plus additions has not been integration-tested; the normal HA app uses SQLite. If MQTT is enabled and publishing fails, retained data may be stale; active wine sensors expire after four minutes without updates. Disable sensors before uninstalling to remove retained Discovery topics. Exclude individual sensors from Recorder if desired.

Upstream LICENSE/NOTICE and authorship are retained. Do not commit credentials, private cellar data, or restricted catalogue files.
