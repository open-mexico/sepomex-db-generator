"""Generate state-level postal-code GeoJSON from official SEPOMEX shapefiles."""

from __future__ import annotations

import json
import logging
import os
import shutil
import ssl
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import shapefile
import truststore
from pyproj import CRS, Transformer

LOGGER = logging.getLogger(__name__)

DEFAULT_DATASET_API_URL = (
    "https://www.datos.gob.mx/api/3/action/package_show?id=codigos_postales_entidad_federativa"
)
DEFAULT_TIMEOUT_SECONDS = 60
DOWNLOAD_ATTEMPTS = 3
RETRYABLE_HTTP_STATUS_CODES = {403, 408, 429, 500, 502, 503, 504}
POSTAL_CODE_FIELDS = ("d_codigo", "d_cp", "codigo", "codigo_postal", "cp")
SHAPEFILE_EXTENSIONS = {".cpg", ".dbf", ".prj", ".shp", ".shx"}
SSL_CONTEXT = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


@dataclass(frozen=True)
class StateConfig:
    """Describe one SEPOMEX state resource and its compatible output name."""

    state_id: str
    source_slug: str
    output_slug: str

    @property
    def filename(self) -> str:
        """Return the mexico-geojson-compatible output filename."""
        return f"{self.state_id}-{self.output_slug}.geojson"

    @property
    def collection_name(self) -> str:
        """Return a deterministic FeatureCollection name."""
        return f"CP_{self.state_id}{self.output_slug}"


STATE_CONFIGS = (
    StateConfig("01", "Ags", "Ags"),
    StateConfig("02", "BC", "Bc"),
    StateConfig("03", "BCS", "Bcs"),
    StateConfig("04", "Camp", "Camp"),
    StateConfig("05", "Coah", "Coah"),
    StateConfig("06", "Col", "Col"),
    StateConfig("07", "Chis", "Chis"),
    StateConfig("08", "Chih", "Chih"),
    StateConfig("09", "CDMX", "Cdmx"),
    StateConfig("10", "Dgo", "Dgo"),
    StateConfig("11", "Gto", "Gto"),
    StateConfig("12", "Gro", "Gro"),
    StateConfig("13", "Hgo", "Hgo"),
    StateConfig("14", "Jal", "Jal"),
    StateConfig("15", "Mex", "Mex"),
    StateConfig("16", "Mich", "Mich"),
    StateConfig("17", "Mor", "Mor"),
    StateConfig("18", "Nay", "Nay"),
    StateConfig("19", "NL", "NL"),
    StateConfig("20", "Oax", "Oax"),
    StateConfig("21", "Pue", "Pue"),
    StateConfig("22", "Qro", "Qro"),
    StateConfig("23", "QRoo", "Qroo"),
    StateConfig("24", "SLP", "SLP"),
    StateConfig("25", "Sin", "Sin"),
    StateConfig("26", "Son", "Son"),
    StateConfig("27", "Tab", "Tab"),
    StateConfig("28", "Tamps", "Tmps"),
    StateConfig("29", "Tlax", "Tlax"),
    StateConfig("30", "Ver", "Ver"),
    StateConfig("31", "Yuc", "Yuc"),
    StateConfig("32", "Zac", "Zac"),
)


def obtener_recursos_shp(
    dataset_api_url: str = DEFAULT_DATASET_API_URL,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, str]:
    """Read official dataset metadata and map SEPOMEX slugs to archive URLs.

    Args:
        dataset_api_url: CKAN ``package_show`` endpoint for the official dataset.
        timeout_seconds: Maximum time to wait for the metadata response.

    Returns:
        Mapping from the archive slug (for example ``Ags``) to its HTTPS URL.

    Raises:
        ValueError: If metadata is malformed, incomplete, or contains unsafe URLs.
    """
    request = urllib.request.Request(
        dataset_api_url,
        headers={"User-Agent": "mexpost-etl/0.1 (+https://github.com/open-mexico)"},
    )
    try:
        with urllib.request.urlopen(
            request,
            timeout=timeout_seconds,
            context=SSL_CONTEXT,
        ) as response:
            payload = json.load(response)
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"Could not load SEPOMEX geospatial metadata: {error}") from error

    resources = payload.get("result", {}).get("resources")
    if payload.get("success") is not True or not isinstance(resources, list):
        raise ValueError("SEPOMEX geospatial metadata has an invalid CKAN response")

    urls_by_slug: dict[str, str] = {}
    for resource in resources:
        if not isinstance(resource, dict) or str(resource.get("format", "")).upper() != "SHP":
            continue
        resource_url = resource.get("url")
        if not isinstance(resource_url, str):
            continue
        parsed_url = urllib.parse.urlparse(resource_url)
        archive_name = Path(parsed_url.path).name
        if parsed_url.scheme != "https" or not archive_name.lower().endswith(".zip"):
            raise ValueError(f"Unsafe SHP resource URL: {resource_url!r}")
        if not archive_name.lower().startswith("cp_"):
            continue
        urls_by_slug[archive_name[3:-4].casefold()] = resource_url

    missing = [
        config.source_slug
        for config in STATE_CONFIGS
        if config.source_slug.casefold() not in urls_by_slug
    ]
    if missing:
        raise ValueError(f"SEPOMEX metadata is missing state archives: {', '.join(missing)}")

    return urls_by_slug


def descargar_archivo(
    url: str,
    destination: Path,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> Path:
    """Download one HTTPS resource atomically, reusing a non-empty local cache."""
    if destination.is_file() and destination.stat().st_size > 0:
        return destination

    parsed_url = urllib.parse.urlparse(url)
    if parsed_url.scheme != "https":
        raise ValueError(f"Only HTTPS downloads are allowed: {url!r}")

    destination.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/zip,application/octet-stream;q=0.9,*/*;q=0.1",
            "User-Agent": "mexpost-etl/0.1 (+https://github.com/open-mexico)",
        },
    )
    temporary_path = destination.with_suffix(f"{destination.suffix}.part")
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            with (
                urllib.request.urlopen(
                    request,
                    timeout=timeout_seconds,
                    context=SSL_CONTEXT,
                ) as response,
                temporary_path.open("wb") as output_handle,
            ):
                shutil.copyfileobj(response, output_handle)
            if temporary_path.stat().st_size == 0:
                raise ValueError(f"Downloaded archive is empty: {url}")
            temporary_path.replace(destination)
            return destination
        except urllib.error.HTTPError as error:
            temporary_path.unlink(missing_ok=True)
            if error.code not in RETRYABLE_HTTP_STATUS_CODES or attempt == DOWNLOAD_ATTEMPTS:
                raise ValueError(f"Could not download SEPOMEX archive '{url}': {error}") from error
            wait_seconds = 2 ** (attempt - 1)
            LOGGER.warning(
                "Download returned HTTP %d; retrying in %d second(s)",
                error.code,
                wait_seconds,
            )
            time.sleep(wait_seconds)
        except (OSError, ValueError) as error:
            temporary_path.unlink(missing_ok=True)
            raise ValueError(f"Could not download SEPOMEX archive '{url}': {error}") from error

    raise RuntimeError("Unreachable download retry state")


def extraer_shapefile(archive_path: Path, extraction_dir: Path) -> Path:
    """Safely extract the shapefile components from an official ZIP archive."""
    extraction_dir.mkdir(parents=True, exist_ok=True)
    for existing_path in extraction_dir.iterdir():
        if existing_path.is_file() and existing_path.suffix.lower() in SHAPEFILE_EXTENSIONS:
            existing_path.unlink()

    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = [
                member
                for member in archive.infolist()
                if Path(member.filename).suffix.lower() in SHAPEFILE_EXTENSIONS
            ]
            if not members:
                raise ValueError("archive contains no shapefile components")

            target_names = [PurePosixPath(member.filename).name.casefold() for member in members]
            if len(target_names) != len(set(target_names)):
                raise ValueError("archive contains duplicate shapefile component names")

            for member in members:
                member_path = PurePosixPath(member.filename)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise ValueError(f"unsafe ZIP member: {member.filename!r}")
                target_path = extraction_dir / member_path.name
                with archive.open(member) as source, target_path.open("wb") as target:
                    shutil.copyfileobj(source, target)
    except (OSError, zipfile.BadZipFile, ValueError) as error:
        raise ValueError(f"Could not extract '{archive_path}': {error}") from error

    shapefiles = sorted(extraction_dir.glob("*.shp"))
    if len(shapefiles) != 1:
        raise ValueError(f"Expected exactly one .shp in '{archive_path}', found {len(shapefiles)}")
    required_paths = [
        shapefiles[0].with_suffix(extension) for extension in (".dbf", ".prj", ".shx")
    ]
    missing = [path.name for path in required_paths if not path.is_file()]
    if missing:
        raise ValueError(f"Shapefile archive is incomplete; missing: {', '.join(missing)}")

    return shapefiles[0]


def _find_postal_code_field(reader: shapefile.Reader) -> str:
    field_names = [str(field[0]) for field in reader.fields[1:]]
    by_normalized_name = {name.casefold(): name for name in field_names}
    for candidate in POSTAL_CODE_FIELDS:
        if candidate.casefold() in by_normalized_name:
            return by_normalized_name[candidate.casefold()]
    raise ValueError(
        f"Shapefile has no supported postal-code field; found: {', '.join(field_names) or '(none)'}"
    )


def _normalize_postal_code(value: object) -> str:
    text = str(value).strip()
    if text.endswith(".0"):
        text = text[:-2]
    if not text.isdigit() or len(text) > 5:
        raise ValueError(f"Invalid postal code in shapefile: {value!r}")
    return text.zfill(5)


def _transform_coordinates(coordinates: object, transformer: Transformer) -> object:
    if (
        isinstance(coordinates, (list, tuple))
        and len(coordinates) >= 2
        and isinstance(coordinates[0], (int, float))
        and isinstance(coordinates[1], (int, float))
    ):
        longitude, latitude = transformer.transform(coordinates[0], coordinates[1])
        return [round(longitude, 7), round(latitude, 7)]
    if not isinstance(coordinates, (list, tuple)):
        raise ValueError("Shapefile geometry contains malformed coordinates")
    return [_transform_coordinates(item, transformer) for item in coordinates]


def _iter_positions(coordinates: object) -> Iterable[Sequence[float]]:
    if (
        isinstance(coordinates, list)
        and len(coordinates) == 2
        and all(isinstance(value, (int, float)) for value in coordinates)
    ):
        yield coordinates
        return
    if not isinstance(coordinates, list):
        raise ValueError("GeoJSON geometry contains malformed coordinates")
    for item in coordinates:
        yield from _iter_positions(item)


def convertir_shapefile_a_geojson(
    shapefile_path: Path,
    output_path: Path,
    collection_name: str,
) -> int:
    """Convert a polygon shapefile to a mexico-geojson-compatible FeatureCollection.

    Args:
        shapefile_path: Path to the ``.shp`` component.
        output_path: Destination GeoJSON file.
        collection_name: Stable name stored in the FeatureCollection.

    Returns:
        Number of written features.
    """
    projection_path = shapefile_path.with_suffix(".prj")
    try:
        source_crs = CRS.from_wkt(projection_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"Could not read CRS from '{projection_path}': {error}") from error
    transformer = Transformer.from_crs(source_crs, CRS.from_epsg(4326), always_xy=True)

    try:
        reader = shapefile.Reader(str(shapefile_path))
    except (OSError, shapefile.ShapefileException) as error:
        raise ValueError(f"Could not read shapefile '{shapefile_path}': {error}") from error

    postal_code_field = _find_postal_code_field(reader)
    features: list[dict[str, object]] = []
    for shape_record in reader.iterShapeRecords():
        geometry = shape_record.shape.__geo_interface__
        geometry_type = geometry.get("type")
        if geometry_type not in {"Polygon", "MultiPolygon"}:
            raise ValueError(f"Unsupported geometry type: {geometry_type!r}")

        postal_code = _normalize_postal_code(shape_record.record[postal_code_field])
        coordinates = _transform_coordinates(geometry["coordinates"], transformer)
        positions = list(_iter_positions(coordinates))
        if not positions:
            raise ValueError(f"Postal code {postal_code} has empty geometry")
        longitudes = [position[0] for position in positions]
        latitudes = [position[1] for position in positions]

        features.append(
            {
                "type": "Feature",
                "properties": {"d_codigo": int(postal_code)},
                "bbox": [
                    min(longitudes),
                    min(latitudes),
                    max(longitudes),
                    max(latitudes),
                ],
                "geometry": {"type": geometry_type, "coordinates": coordinates},
            }
        )

    features.sort(key=lambda feature: feature["properties"]["d_codigo"])
    if not features:
        raise ValueError(f"Shapefile '{shapefile_path}' contains no polygon features")
    feature_bboxes = [feature["bbox"] for feature in features]
    collection_bbox = [
        min(bbox[0] for bbox in feature_bboxes),
        min(bbox[1] for bbox in feature_bboxes),
        max(bbox[2] for bbox in feature_bboxes),
        max(bbox[3] for bbox in feature_bboxes),
    ]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=output_path.parent,
        prefix=f".{output_path.name}.",
        suffix=".tmp",
        delete=False,
    ) as output_handle:
        output_handle.write('{\n"type":"FeatureCollection",\n')
        output_handle.write(f'"name":{json.dumps(collection_name, ensure_ascii=False)},\n')
        output_handle.write(f'"bbox":{json.dumps(collection_bbox, separators=(",", ":"))},\n')
        output_handle.write('"features":[\n')
        for index, feature in enumerate(features):
            json.dump(
                feature,
                output_handle,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            output_handle.write(",\n" if index < len(features) - 1 else "\n")
        output_handle.write("]\n}\n")
        temporary_path = Path(output_handle.name)
    temporary_path.replace(output_path)
    return len(features)


def generar_geojson_sep(
    output_dir: str | Path,
    cache_dir: str | Path,
    dataset_api_url: str = DEFAULT_DATASET_API_URL,
) -> list[Path]:
    """Download official state SHPs and generate the 32 compatible GeoJSON files."""
    output_path = Path(output_dir)
    cache_path = Path(cache_dir)
    resources = obtener_recursos_shp(dataset_api_url)
    generated_paths: list[Path] = []

    for config in STATE_CONFIGS:
        resource_url = resources[config.source_slug.casefold()]
        archive_path = cache_path / "archives" / f"CP_{config.source_slug}.zip"
        extracted_dir = cache_path / "extracted" / config.state_id
        LOGGER.info("Preparing official geometry for state %s", config.state_id)
        descargar_archivo(resource_url, archive_path)
        shapefile_path = extraer_shapefile(archive_path, extracted_dir)
        geojson_path = output_path / config.filename
        feature_count = convertir_shapefile_a_geojson(
            shapefile_path,
            geojson_path,
            config.collection_name,
        )
        LOGGER.info("Generated %s with %d features", geojson_path, feature_count)
        generated_paths.append(geojson_path)

    return generated_paths


def main() -> None:
    """Generate all official state GeoJSON files from the command line."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    output_dir = Path(os.getenv("GEOJSON_OUTPUT_DIR", "dist/geojson"))
    cache_dir = Path(os.getenv("SHAPEFILE_CACHE_DIR", "dist/shapefiles"))
    dataset_api_url = os.getenv("SEPOMEX_GEO_DATASET_URL", DEFAULT_DATASET_API_URL)
    generated_paths = generar_geojson_sep(output_dir, cache_dir, dataset_api_url)
    LOGGER.info("Generated %d state GeoJSON files in %s", len(generated_paths), output_dir)


if __name__ == "__main__":
    main()
