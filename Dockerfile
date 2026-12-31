FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY clone_baraka_to_baqala.py baraka_catalog_transfer_audit.py baraka_heinz_sauces_seed.py baraka-heinz-sauces-catalog.json baraka_tissues_seed.py baraka-tissues-catalog.json baraka_baby_diapers_seed.py baraka-baby-diapers-catalog.json baraka_laundry_sachets_dishwash_seed.py baraka-laundry-sachets-dishwash-catalog.json baraka_laundry_soap_seed.py baraka-laundry-soap-catalog.json baraka_yogurt_seed.py baraka-yogurt-brands-catalog.json baraka_basbousa_desserts_seed.py baraka-basbousa-desserts-catalog.json baraka_dreem_baking_seed.py baraka-dreem-baking-catalog.json baraka_bulk_deli_seed.py baraka-bulk-deli-catalog.json baraka_cheese_catalog_seed.py baraka-cheese-brands-catalog.json baraka_fox_chips_seed.py baraka-fox-chips-catalog.json baraka_mega_icecream_catalog_seed.py baraka-mega-icecream-catalog.json baraka_icecream_catalog_seed.py baraka-friday-jersey-icecream-catalog.json baraka_bashayer_juice_catalog_seed.py baraka-bashayer-juice-catalog.json baraka_energy_drinks_catalog_seed.py baraka-energy-drinks-catalog.json baraka_juices_milk_catalog_seed.py baraka-juices-milk-catalog.json baraka_chip_catalog_seed.py baraka-chips-catalog.json catalog_file_import.py catalog-import.js menu-loading.js chat_notifications.py verified-price-supplement-20261013.json.gz catalog_expansion.py catalog-expansion-20261013.json.gz expanded-market-catalog.json verified-market-prices-20261013.json.gz server.py store.html account_support.py wallet_controls.py index.html maps.js leaflet.js leaflet.css features.js icon.svg icon-192.png icon-512.png sw.js ./
COPY vendor/ ./vendor/
COPY banner-art/ ./banner-art/
COPY android-app/app/src/main/res/raw/tone_*.wav ./android-app/app/src/main/res/raw/
COPY product-photo-*.jpg market-catalog.zip health-beauty-catalog.zip ./
ENV WALLAHA_BIND=0.0.0.0 WALLAHA_PORT=8080 WALLAHA_DB_PATH=/data/wallaha.sqlite3
RUN mkdir -p /data
EXPOSE 8080
CMD ["python3", "server.py"]
