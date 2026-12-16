# MexPost Data ETL Documentation

## Overview

This project downloads the official SEPOMEX postal catalog and state shapefiles, converts the
geometries to WGS84 GeoJSON, and builds reproducible SQLite databases.

## Outputs

- `dist/geojson/`: 32 state-level FeatureCollections compatible with `mexico-geojson`.
- `dist/db_postal.sqlite`: normalized postal lookup data.
- `dist/db_geo.sqlite`: postal data enriched with GeoJSON, bounding boxes, and centroids.

## Modules

- `src.extract`: data extraction from SEPOMEX source.
- `src.geojson`: official SHP discovery, download, reprojection, and GeoJSON generation.
- `src.transform`: schema normalization and data cleaning.
- `src.load`: relational and geospatial SQLite loading.
- `src.utils`: shared helper utilities.
- `src.main`: pipeline entry point.

## Build the docs

```bash
mkdocs build --strict
mkdocs serve
```

## API Reference

The API reference can be generated from docstrings using `mkdocstrings`.
Add dedicated pages under `docs/` as the codebase evolves.
