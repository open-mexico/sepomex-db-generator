"""Tests for command-line ETL orchestration."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

import src.geojson as geojson
import src.main as etl


@pytest.mark.parametrize("use_existing_geojson", [True, False])
def test_etl_main_uses_existing_or_generated_geometry(
    tmp_path,
    monkeypatch,
    use_existing_geojson,
) -> None:
    """The ETL generates geometry only when an explicit local source is absent."""
    raw = pd.DataFrame({"raw": [1]})
    estados = pd.DataFrame({"id": ["01"]})
    municipios = pd.DataFrame({"id": ["001"]})
    colonias = pd.DataFrame({"codigo": ["01000"]})
    calls: dict[str, object] = {}
    output_dir = tmp_path / "dist"

    monkeypatch.setenv("OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("SEPOMEX_URL", "https://example.test/postal.txt")
    if use_existing_geojson:
        monkeypatch.setenv("GEOJSON_PATH", str(tmp_path / "existing"))
    else:
        monkeypatch.delenv("GEOJSON_PATH", raising=False)
        monkeypatch.setenv("SHAPEFILE_CACHE_DIR", str(tmp_path / "cache"))
        monkeypatch.setenv("SEPOMEX_GEO_DATASET_URL", "https://example.test/api")

    monkeypatch.setattr(
        etl,
        "descargar_datos_sepomex",
        lambda url: (calls.update({"url": url}), raw)[1],
    )
    monkeypatch.setattr(
        etl,
        "normalizar_datos",
        lambda _raw: (estados, municipios, colonias),
    )
    monkeypatch.setattr(
        etl,
        "generar_geojson_sep",
        lambda output, cache, url: calls.update(
            {"geo_output": output, "geo_cache": cache, "geo_url": url}
        ),
    )
    monkeypatch.setattr(
        etl,
        "guardar_db_postal",
        lambda *_args: calls.update({"postal_saved": True}),
    )
    monkeypatch.setattr(
        etl,
        "guardar_db_geo",
        lambda *_args: calls.update({"geo_saved": True, "geo_input": _args[-1]}),
    )

    etl.main()

    assert calls["url"] == "https://example.test/postal.txt"
    assert calls["postal_saved"] is True
    assert calls["geo_saved"] is True
    if use_existing_geojson:
        assert "geo_output" not in calls
        assert calls["geo_input"] == tmp_path / "existing"
    else:
        assert calls["geo_output"] == output_dir / "geojson"
        assert calls["geo_cache"] == tmp_path / "cache"
        assert calls["geo_url"] == "https://example.test/api"
        assert calls["geo_input"] == output_dir / "geojson"


def test_geojson_main_reads_cli_environment(tmp_path, monkeypatch) -> None:
    """The standalone entry point forwards configurable output, cache, and metadata paths."""
    calls: dict[str, object] = {}
    output_dir = tmp_path / "geojson"
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("GEOJSON_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("SHAPEFILE_CACHE_DIR", str(cache_dir))
    monkeypatch.setenv("SEPOMEX_GEO_DATASET_URL", "https://example.test/api")
    monkeypatch.setattr(
        geojson,
        "generar_geojson_sep",
        lambda output, cache, url: (
            calls.update({"output": output, "cache": cache, "url": url})
            or [Path(output) / "01-Ags.geojson"]
        ),
    )

    geojson.main()

    assert calls == {
        "output": output_dir,
        "cache": cache_dir,
        "url": "https://example.test/api",
    }
