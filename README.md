# 🇲🇽 MexPost Data
## Base de Datos de Codigos Postales y GeoJSON de Mexico (SEPOMEX)

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![SQLite](https://img.shields.io/badge/SQLite-Optimized-lightgrey.svg)](https://www.sqlite.org/)
[![License: BSD 3-Clause](https://img.shields.io/badge/License-BSD%203--Clause-blue.svg)](LICENSE)
[![LinkedIn][linkedin-shield]][linkedin-url]

Pipeline ETL reproducible para descargar, normalizar y cruzar el catalogo oficial de codigos
postales de Mexico (SEPOMEX) con sus limites geograficos oficiales. Genera GeoJSON por entidad
federativa y dos bases de datos SQLite listas para integracion en APIs, busqueda postal y casos
de uso geoespacial.

- `dist/geojson/*.geojson`: 32 archivos por entidad compatibles con `mexico-geojson`.
- `dist/db_postal.sqlite`: base de datos relacional para consultas postales de alto rendimiento.
- `dist/db_geo.sqlite`: base de datos con geometria GeoJSON, bounding boxes y centroides.

---

## Abstract (English)

`base-datos-postales` is an open-source ETL pipeline that transforms SEPOMEX postal open data
into 32 state-level GeoJSON files and two production-ready SQLite databases: a lightweight
relational database for fast lookup workloads and a geospatial database enriched with polygons,
bounding boxes, and centroids.

The pipeline includes deterministic normalization, duplicate-safe identifiers, optimized SQLite
batch loading, search-focused indexes, and a geographic coverage audit log for postal codes
without matching geometry.

## Resumen (Espanol)

`base-datos-postales` convierte los datos abiertos de SEPOMEX en 32 archivos GeoJSON y dos
salidas SQLite listas para produccion: una version relacional ligera para autocompletado y
busqueda, y una version espacial para geocodificacion inversa y analitica territorial.

Incluye normalizacion relacional, identificadores estables, carga masiva optimizada con PRAGMAs
de SQLite, indices de consulta y auditoria automatica de codigos postales sin cobertura
geografica.

---

## Objetivo

Proveer una fuente de verdad postal reproducible, auditable y actualizable para Mexico, evitando
el uso de snapshots estaticos desactualizados y facilitando su integracion en sistemas reales.

## Caracteristicas Principales

- Extraccion automatizada de SEPOMEX desde datos abiertos oficiales.
- Descarga de los 32 SHP oficiales y cache local reutilizable.
- Reproyeccion desde Lambert Conformal Conic a WGS84 (`EPSG:4326`).
- Generacion determinista de GeoJSON por entidad con `d_codigo`, `bbox` y poligono.
- Normalizacion en tablas relacionales (`estados`, `municipios`, `colonias`) con deduplicacion.
- Identificadores estables (`codigo_id`, `municipio_uid`) para integridad y joins robustos.
- Inyeccion de geometria GeoJSON por codigo postal en `db_geo.sqlite`.
- Calculo de bounding box (`min_lon`, `min_lat`, `max_lon`, `max_lat`) y centroide
  (`centro_lon`, `centro_lat`).
- Resolucion de duplicados GeoJSON priorizando poligonos con bbox valido.
- Indices simples, compuestos (`COLLATE NOCASE`) y espaciales para consultas en milisegundos.
- Vista `vw_colonias_busqueda` para consultas directas de colonia + municipio.
- Log de auditoria (`dist/db_geo_errores.log`) para codigos sin geometria asignada.

## Fuentes de Datos

1. Catalogo postal SEPOMEX:
   https://www.correosdemexico.gob.mx/datosabiertos/cp/cpdescarga.txt
2. Delimitacion geografica oficial por entidad (SHP):
   https://www.datos.gob.mx/es/dataset/codigos_postales_entidad_federativa
3. Formato de salida de referencia:
   https://github.com/open-mexico/mexico-geojson

El catalogo postal de texto no contiene coordenadas. Los poligonos se obtienen de los SHP
oficiales; el pipeline no intenta inferir geometrias a partir de nombres o codigos postales.

## Estructura del Repositorio

```text
.
├── datos_geojson/            # Fuente GeoJSON local opcional (submodulo compatible)
├── dist/
│   ├── geojson/              # 32 GeoJSON generados
│   ├── shapefiles/           # Cache de SHP oficiales
│   ├── db_postal.sqlite
│   └── db_geo.sqlite
├── docs/                     # Project documentation and notebook guidelines
├── scripts/                  # Utility scripts (checks and automation)
├── src/                      # ETL, descarga SHP y conversion GeoJSON
├── tests/                    # Pytest test suite and fixtures
├── mkdocs.yml                # Documentation site configuration
├── pyproject.toml            # Project metadata + quality tool settings
├── requirements.txt          # Runtime dependencies
└── requirements-dev.txt      # Development and QA dependencies
```

## Estructura dase de datos

> [!IMPORTANT]  
> Esta es el diagrama completo con los datos geometricos (GeoJSON).


```mermaid
classDiagram
direction BT

class colonias {
    codigo : text
    nombre : text
    tipo : text
    ciudad : text
    zona : text
    estado_id : text
    municipio_id : text
    municipio_uid : text
    codigo_id : text
    nombre_normalizado : text
    geometria : text
    min_lon : real
    min_lat : real
    max_lon : real
    max_lat : real
    centro_lon : real
    centro_lat : real
}

class estados {
    id : text
    nombre : text
}

class municipios {
    id : text
    nombre : text
    estado_id : text
    municipio_uid : text
    nombre_normalizado : text
}

class sqlite_master {
    type : text
    name : text
    tbl_name : text
    rootpage : int
    sql : text
}

class vw_colonias_busqueda {
    codigo_id : text
    codigo : text
    colonia_nombre : text
    colonia_nombre_normalizado : text
    tipo : text
    ciudad : text
    zona : text
    estado_id : text
    municipio_id : text
    municipio_uid : text
    municipio_nombre : text
    municipio_nombre_normalizado : text
    geometria : text
    min_lon : real
    min_lat : real
    max_lon : real
    max_lat : real
    centro_lon : real
    centro_lat : real
}

colonias --> estados : "estado_id"
colonias --> municipios : "municipio_id"
municipios --> estados : "estado_id"
vw_colonias_busqueda --> estados : "estado_id"
vw_colonias_busqueda --> municipios : "municipio_id"
```

## Instalacion y Uso

### 1. Clonar el repositorio

```bash
git clone https://github.com/open-mexico/sepomex-db-generator.git
cd sepomex-db-generator
```

### 2. Configurar entorno reproducible

Opcion A: `virtualenv` (recomendada)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements-dev.txt
```

Opcion B: `conda`

```bash
conda create -n mexpost python=3.11 -y
conda activate mexpost
pip install --upgrade pip
pip install -r requirements-dev.txt
```

### 3. Ejecutar el pipeline ETL

```bash
python -m src.main
```

Si `GEOJSON_PATH` no esta definido, el pipeline descarga los SHP oficiales, genera los 32
GeoJSON y usa esos archivos para construir `db_geo.sqlite`. Las descargas se conservan en cache
para ejecuciones posteriores.

Tambien puedes usar el entrypoint instalado:

```bash
mexpost-etl
```

### Generar solamente los GeoJSON

```bash
python -m src.geojson
# o, con el paquete instalado:
mexpost-geojson
```

La salida conserva el contrato consumido por `sepomex-db-generator` y la distribucion de
`mexico-geojson`:

```json
{
  "type": "FeatureCollection",
  "name": "CP_01Ags",
  "bbox": [-102.8741766, 21.6222665, -101.7789005, 22.4595897],
  "features": [
    {
      "type": "Feature",
      "properties": {"d_codigo": 20049},
      "bbox": [-102.325, 21.89, -102.321, 21.893],
      "geometry": {
        "type": "Polygon",
        "coordinates": [[
          [-102.325, 21.89],
          [-102.321, 21.89],
          [-102.321, 21.893],
          [-102.325, 21.893],
          [-102.325, 21.89]
        ]]
      }
    }
  ]
}
```

Variables de entorno opcionales:

- `SEPOMEX_URL`: reemplazo de la URL de origen.
- `OUTPUT_DIR`: directorio de salida para las bases generadas.
- `GEOJSON_PATH`: usa un directorio GeoJSON existente y omite la generacion desde SHP.
- `GEOJSON_OUTPUT_DIR`: salida del comando independiente (por defecto `dist/geojson`).
- `SHAPEFILE_CACHE_DIR`: cache de ZIP/SHP (por defecto `dist/shapefiles`).
- `SEPOMEX_GEO_DATASET_URL`: reemplazo del endpoint CKAN oficial.

## Modelo de Datos para Busqueda

El proceso ETL incluye una relacion explicita entre colonias y municipios para consultas rapidas
y precisas:

- `municipios.municipio_uid`: formato
  `{estado_id}-{municipio_id}-{nombre_municipio_normalizado}`.
- `colonias.municipio_uid`: clave de relacion directa a `municipios.municipio_uid`.
- `colonias.codigo_id`: identificador estable por estado + codigo postal + nombre.
- `vw_colonias_busqueda`: vista denormalizada para consumo inmediato.

Restricciones de integridad via indices `UNIQUE`:

- `colonias(codigo_id)`
- `municipios(municipio_uid)`

Ejemplo:

```sql
SELECT codigo, colonia_nombre, municipio_nombre
FROM vw_colonias_busqueda
WHERE codigo = '01000' AND colonia_nombre_normalizado = 'san angel';
```

## Consultas SQL de Ejemplo

```sql
-- Buscar colonias por codigo postal
SELECT codigo, colonia_nombre, municipio_nombre
FROM vw_colonias_busqueda
WHERE codigo = '06600';

-- Autocompletado por nombre normalizado
SELECT codigo, colonia_nombre, municipio_nombre
FROM vw_colonias_busqueda
WHERE colonia_nombre_normalizado LIKE 'roma%'
LIMIT 10;

-- Filtro por bounding box (db_geo.sqlite)
SELECT codigo, colonia_nombre, municipio_nombre
FROM vw_colonias_busqueda
WHERE min_lat <= 19.4326 AND max_lat >= 19.4326
  AND min_lon <= -99.1332 AND max_lon >= -99.1332;
```

## Pruebas y Calidad

```bash
# Lint
ruff check .

# Format check
ruff format --check .

# Tests + coverage threshold
pytest
```

Tasks definidos en `pyproject.toml`:

```bash
poe check
poe fix
```

## Pre-commit

```bash
pre-commit install
pre-commit run --all-files
```

## Documentacion

```bash
mkdocs build --strict
mkdocs serve
```

Paginas principales:

- `docs/index.md`
- `docs/nb_guide.md`

## Integracion Continua

El workflow de GitHub Actions valida:

- `ruff check .`
- `ruff format --check .`
- `pytest` con cobertura (artefacto `coverage.xml`)
- validacion opcional de notebooks cuando existan

## Contribuir

Consulta `CONTRIBUTING.md` antes de abrir un pull request.

## Licencia

Este proyecto esta licenciado bajo BSD 3-Clause. Ver `LICENSE`.

Los archivos geograficos generados derivan del conjunto
`Codigos postales por entidad federativa` de SEPOMEX/datos.gob.mx, publicado bajo
[Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/). Al
redistribuirlos, conserva la atribucion a la fuente oficial. El catalogo postal puede estar
sujeto ademas a los terminos publicados por Correos de Mexico.

## Palabras Clave SEO

codigos postales Mexico, SEPOMEX SQLite, base de datos postal Mexico, GeoJSON colonias Mexico,
geocodificacion inversa Mexico, ETL Python SEPOMEX, base de datos geoespacial Mexico,
colonias municipios estados Mexico, open data Mexico, CP Mexico API.

[linkedin-shield]: https://img.shields.io/badge/-LinkedIn-black.svg?style=flat-square&logo=linkedin&colorB=555
[linkedin-url]: https://www.linkedin.com/in/macarthuror/
