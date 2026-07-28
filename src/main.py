"""Main ETL entry point for generating relational and geospatial SQLite databases."""

from __future__ import annotations

import logging
import os
from pathlib import Path

from src.extract import descargar_datos_sepomex
from src.geojson import DEFAULT_DATASET_API_URL, generar_geojson_sep
from src.load import guardar_db_geo, guardar_db_postal
from src.transform import normalizar_datos

DEFAULT_SEPOMEX_URL = "https://www.correosdemexico.gob.mx/datosabiertos/cp/cpdescarga.txt"


def _configure_logging() -> None:
    """Configure baseline logging for CLI execution."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )


def main() -> None:
    """Run the ETL pipeline end-to-end."""
    _configure_logging()

    sepomex_url = os.getenv("SEPOMEX_URL", DEFAULT_SEPOMEX_URL)
    output_dir = Path(os.getenv("OUTPUT_DIR", "dist"))

    logging.info("Starting ETL pipeline")
    df_crudo = descargar_datos_sepomex(sepomex_url)
    estados, municipios, colonias = normalizar_datos(df_crudo)
    guardar_db_postal(estados, municipios, colonias, output_dir / "db_postal.sqlite")

    configured_geojson_path = os.getenv("GEOJSON_PATH")
    if configured_geojson_path:
        geojson_path = Path(configured_geojson_path)
    else:
        geojson_path = output_dir / "geojson"
        shapefile_cache_path = Path(
            os.getenv("SHAPEFILE_CACHE_DIR", str(output_dir / "shapefiles"))
        )
        geo_dataset_url = os.getenv("SEPOMEX_GEO_DATASET_URL", DEFAULT_DATASET_API_URL)
        generar_geojson_sep(geojson_path, shapefile_cache_path, geo_dataset_url)

    guardar_db_geo(estados, municipios, colonias, output_dir / "db_geo.sqlite", geojson_path)
    logging.info("Databases generated successfully in %s", output_dir)


if __name__ == "__main__":
    main()
