"""Tests for official SHP download and GeoJSON generation."""

from __future__ import annotations

import io
import json
import urllib.error
import zipfile
from pathlib import Path

import pytest
import shapefile
from pyproj import CRS, Transformer

import src.geojson as geojson


def _write_sample_shapefile(base_path: Path, field_name: str = "d_cp") -> Path:
    """Create a projected polygon shapefile similar to the official SEPOMEX source."""
    base_path.parent.mkdir(parents=True, exist_ok=True)
    source_crs = CRS.from_proj4(
        "+proj=lcc +lat_1=17.5 +lat_2=29.5 +lat_0=12 +lon_0=-102 "
        "+x_0=2500000 +y_0=0 +datum=WGS84 +units=m +no_defs"
    )
    project = Transformer.from_crs(CRS.from_epsg(4326), source_crs, always_xy=True)
    lon_lat_ring = [
        (-102.325, 21.890),
        (-102.321, 21.890),
        (-102.321, 21.893),
        (-102.325, 21.893),
        (-102.325, 21.890),
    ]
    projected_ring = [
        project.transform(longitude, latitude) for longitude, latitude in lon_lat_ring
    ]

    with shapefile.Writer(str(base_path), shapeType=shapefile.POLYGON) as writer:
        writer.field(field_name, "C", size=5)
        writer.poly([projected_ring])
        writer.record("01000")

    base_path.with_suffix(".prj").write_text(source_crs.to_wkt(), encoding="utf-8")
    return base_path.with_suffix(".shp")


@pytest.mark.data
def test_state_catalog_matches_mexico_geojson_layout() -> None:
    """The catalog must cover every state with stable, unique output filenames."""
    assert len(geojson.STATE_CONFIGS) == 32
    assert [config.state_id for config in geojson.STATE_CONFIGS] == [
        f"{state_id:02d}" for state_id in range(1, 33)
    ]
    filenames = [config.filename for config in geojson.STATE_CONFIGS]
    assert len(set(filenames)) == 32
    assert filenames[0] == "01-Ags.geojson"
    assert filenames[8] == "09-Cdmx.geojson"
    assert filenames[-1] == "32-Zac.geojson"


def test_obtener_recursos_shp_validates_complete_ckan_metadata(monkeypatch) -> None:
    """Official metadata is normalized by archive slug, independent of resource order."""
    resources = [
        {
            "format": "SHP",
            "url": (f"https://example.test/sepomex/CP_{config.source_slug}.zip"),
        }
        for config in reversed(geojson.STATE_CONFIGS)
    ]
    response = io.BytesIO(
        json.dumps({"success": True, "result": {"resources": resources}}).encode()
    )
    monkeypatch.setattr(geojson.urllib.request, "urlopen", lambda *_args, **_kwargs: response)

    result = geojson.obtener_recursos_shp("https://example.test/api")

    assert len(result) == 32
    assert result["ags"].endswith("/CP_Ags.zip")
    assert result["cdmx"].endswith("/CP_CDMX.zip")


def test_obtener_recursos_shp_rejects_missing_state(monkeypatch) -> None:
    """Incomplete official metadata must fail instead of producing partial coverage."""
    response = io.BytesIO(json.dumps({"success": True, "result": {"resources": []}}).encode())
    monkeypatch.setattr(geojson.urllib.request, "urlopen", lambda *_args, **_kwargs: response)

    with pytest.raises(ValueError, match="missing state archives"):
        geojson.obtener_recursos_shp("https://example.test/api")


def test_descargar_archivo_is_atomic_and_reuses_cache(tmp_path, monkeypatch) -> None:
    """Downloads use a temporary file and a valid cache avoids another request."""
    destination = tmp_path / "archives" / "CP_Ags.zip"
    response = io.BytesIO(b"zip-content")
    calls = 0

    def fake_urlopen(*_args, **_kwargs):
        nonlocal calls
        calls += 1
        return response

    monkeypatch.setattr(geojson.urllib.request, "urlopen", fake_urlopen)

    assert geojson.descargar_archivo("https://example.test/CP_Ags.zip", destination) == destination
    assert destination.read_bytes() == b"zip-content"
    assert not destination.with_suffix(".zip.part").exists()
    assert geojson.descargar_archivo("https://example.test/CP_Ags.zip", destination) == destination
    assert calls == 1


def test_descargar_archivo_retries_transient_http_error(tmp_path, monkeypatch) -> None:
    """A transient portal rejection is retried without keeping a partial artifact."""
    responses = [
        urllib.error.HTTPError(
            "https://example.test/CP_Ags.zip",
            403,
            "Forbidden",
            {},
            None,
        ),
        io.BytesIO(b"zip-content"),
    ]

    def fake_urlopen(*_args, **_kwargs):
        response = responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(geojson.urllib.request, "urlopen", fake_urlopen)
    waits: list[int] = []
    monkeypatch.setattr(geojson.time, "sleep", waits.append)
    destination = tmp_path / "CP_Ags.zip"

    geojson.descargar_archivo("https://example.test/CP_Ags.zip", destination)

    assert destination.read_bytes() == b"zip-content"
    assert waits == [1]


def test_extraer_shapefile_rejects_path_traversal(tmp_path) -> None:
    """ZIP members cannot escape the controlled extraction directory."""
    archive_path = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("../outside.shp", b"unsafe")

    with pytest.raises(ValueError, match="unsafe ZIP member"):
        geojson.extraer_shapefile(archive_path, tmp_path / "extracted")
    assert not (tmp_path / "outside.shp").exists()


@pytest.mark.data
def test_convertir_shapefile_a_geojson_matches_target_contract(tmp_path) -> None:
    """Projected official-style data becomes WGS84 GeoJSON with bbox and postal code."""
    shapefile_path = _write_sample_shapefile(tmp_path / "CP_Ags")
    output_path = tmp_path / "01-Ags.geojson"

    feature_count = geojson.convertir_shapefile_a_geojson(
        shapefile_path,
        output_path,
        "CP_01Ags",
    )

    result = json.loads(output_path.read_text(encoding="utf-8"))
    feature = result["features"][0]
    assert feature_count == 1
    assert result["type"] == "FeatureCollection"
    assert result["name"] == "CP_01Ags"
    assert "crs" not in result
    assert feature["properties"] == {"d_codigo": 1000}
    assert feature["geometry"]["type"] == "Polygon"
    assert feature["bbox"] == pytest.approx([-102.325, 21.890, -102.321, 21.893], abs=1e-6)
    assert result["bbox"] == feature["bbox"]


def test_convertir_shapefile_rejects_unknown_postal_field(tmp_path) -> None:
    """A schema change in the official source is surfaced explicitly."""
    shapefile_path = _write_sample_shapefile(tmp_path / "CP_Ags", field_name="other")

    with pytest.raises(ValueError, match="no supported postal-code field"):
        geojson.convertir_shapefile_a_geojson(
            shapefile_path,
            tmp_path / "output.geojson",
            "CP_01Ags",
        )


def test_generar_geojson_sep_orchestrates_download_extract_and_convert(
    tmp_path, monkeypatch
) -> None:
    """The high-level flow writes the configured state artifact and returns its path."""
    config = geojson.StateConfig("01", "Ags", "Ags")
    shapefile_path = _write_sample_shapefile(tmp_path / "source" / "CP_Ags")
    monkeypatch.setattr(geojson, "STATE_CONFIGS", (config,))
    monkeypatch.setattr(
        geojson,
        "obtener_recursos_shp",
        lambda _url: {"ags": "https://example.test/CP_Ags.zip"},
    )
    monkeypatch.setattr(
        geojson,
        "descargar_archivo",
        lambda _url, destination: destination,
    )
    monkeypatch.setattr(
        geojson,
        "extraer_shapefile",
        lambda _archive, _destination: shapefile_path,
    )

    generated = geojson.generar_geojson_sep(
        tmp_path / "geojson",
        tmp_path / "cache",
        "https://example.test/api",
    )

    assert generated == [tmp_path / "geojson" / "01-Ags.geojson"]
    assert generated[0].is_file()
