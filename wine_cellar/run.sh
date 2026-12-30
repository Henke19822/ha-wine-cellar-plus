#!/usr/bin/with-contenv bashio
# The cellar lives in one file inside the app (/data), which Home Assistant backups include.
export PORT=8099
export DB_TYPE=sqlite
export SQLITE_PATH=/data/winecellar.db
bashio::log.info "Starting Wine Cellar Plus with its built-in database (${SQLITE_PATH})"
if bashio::config.false 'auto_images'; then export AUTO_IMAGES=0; else export AUTO_IMAGES=1; fi
export WINE_CELLAR_PLUS=1
export AUTO_PRICES=0
export PLUS_WEB_LOOKUP=0
export WINDOW_AI_ENTITY="$(bashio::config 'window_ai_entity')"
if [[ "$WINDOW_AI_ENTITY" == "null" ]]; then export WINDOW_AI_ENTITY=ai_task.google_ai_task; fi
if bashio::config.true 'web_lookup'; then export PLUS_WEB_LOOKUP=1; fi
if bashio::config.has_value 'openai_lookup_key'; then export OPENAI_LOOKUP_KEY="$(bashio::config 'openai_lookup_key')"; fi
if bashio::config.has_value 'brave_image_key'; then export BRAVE_IMAGE_KEY="$(bashio::config 'brave_image_key')"; fi
if bashio::config.has_value 'openai_lookup_model'; then export OPENAI_LOOKUP_MODEL="$(bashio::config 'openai_lookup_model')"; fi
if bashio::config.has_value 'eur_sek_rate'; then export EUR_SEK="$(bashio::config 'eur_sek_rate')"; fi
if bashio::config.has_value 'label_ai_key'; then export LABEL_AI_KEY="$(bashio::config 'label_ai_key')"; fi
if bashio::config.has_value 'label_ai_model'; then export LABEL_AI_MODEL="$(bashio::config 'label_ai_model')"; fi
if bashio::config.has_value 'label_ai_provider'; then export LABEL_AI_PROVIDER="$(bashio::config 'label_ai_provider')"; fi
if bashio::config.has_value 'claude_api_key'; then export CLAUDE_API_KEY="$(bashio::config 'claude_api_key')"; fi
if bashio::config.has_value 'claude_model'; then export CLAUDE_MODEL="$(bashio::config 'claude_model')"; fi
exec python3 /app/server.py
