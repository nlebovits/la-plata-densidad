"""Genera `la-plata-densidad.ipynb` a partir de celdas definidas aquí.

Mantener el notebook como código facilita editarlo y re-generarlo. El artefacto
para compartir es el .ipynb resultante (y el index.html renderizado).
"""
import nbformat as nbf

nb = nbf.v4.new_notebook()
cells = []
md = lambda s: cells.append(nbf.v4.new_markdown_cell(s.strip("\n")))
code = lambda s: cells.append(nbf.v4.new_code_cell(s.strip("\n")))

# ---------------------------------------------------------------- Portada
md(r"""
# Densidad edilicia en La Plata a partir de datos globales abiertos

*Cómo estimar el volumen y la altura de lo construido en el casco urbano de La Plata
comparando dos conjuntos de datos globales y abiertos —y cómo hacerlo **rápido**
gracias a los formatos optimizados para la nube.*

> ⚠️ **Aviso importante.** Este cuaderno fue generado **al 100 % con Claude (IA)**, con el
> único fin de ganar velocidad. **Puede contener errores** y **no ha sido revisado ni
> verificado de forma sustantiva.** Tomá los resultados como un punto de partida para
> explorar y adaptar —no como valores validados.

Este cuaderno compara dos fuentes independientes, ambas gratuitas y de cobertura mundial:

| Fuente | Qué aporta | Resolución |
|---|---|---|
| **GHSL GHS-BUILT-H** (Centro Común de Investigación de la Comisión Europea) | Altura media de lo edificado por celda | ráster de 100 m |
| **GlobalBuildingAtlas LOD1** (Universidad Técnica de Múnich, vía Source Cooperative) | Huella y altura de **cada** edificio | vectorial, por edificio |

La idea es doble: (1) mostrar el **flujo de trabajo reproducible** para traer estos
datos sólo para La Plata, y (2) obtener un **rango de estimación** del volumen
construido usando dos métodos distintos. Las citas completas de las fuentes están al final.
""")

md(r"""
## ¿Por qué "optimizado para la nube"?

Los dos conjuntos son **enormes** a escala global (el GlobalBuildingAtlas tiene ~2.700
millones de edificios; el mosaico de GHSL cubre todo el planeta). Descargarlos enteros
sería inviable. La clave es que ambos están publicados en **formatos que permiten leer
sólo el pedazo que nos interesa** sin bajar el resto:

- **GeoParquet 1.1** (GlobalBuildingAtlas): cada archivo trae una columna `bbox`
  (caja envolvente) por fila y está ordenado espacialmente. Al filtrar por esa columna,
  el motor de consulta **descarta los bloques que no tocan La Plata** y sólo transfiere
  por la red unos pocos MB —en lugar del **~1 GB** que pesa el mosaico de 5°×5° donde cae
  la ciudad.
- **GeoTIFF por celdas** (GHSL): el mundo está partido en teselas; bajamos **una sola**
  (~5 MB, cubre 1.000 km) y recortamos al área de interés con lecturas por ventana.

Si uno **ignora** estas optimizaciones —por ejemplo, bajando el dataset global o leyendo
el archivo entero sin filtro espacial— el mismo análisis pasa de segundos a **muchos
minutos u horas**. Ese es el punto central de este cuaderno.

> **Entorno.** Las dependencias están declaradas en `pyproject.toml`. Con
> [uv](https://docs.astral.sh/uv/) instalado, basta con `uv sync` y luego
> `uv run jupyter lab` (o ejecutar este cuaderno directamente).
""")

# ---------------------------------------------------------------- Setup
code(r"""
from pathlib import Path
import zipfile

import requests
import duckdb
import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import box as shbox
import rioxarray  # activa el accesor .rio en xarray  # noqa: F401
import matplotlib as mpl
import matplotlib.pyplot as plt

from lonboard import Map, PolygonLayer
from lonboard.colormap import apply_continuous_cmap

DATA = Path("data")
DATA.mkdir(exist_ok=True)

# Sistemas de coordenadas que usaremos
CRS_WGS84 = "EPSG:4326"        # lon/lat, para la web y lonboard
CRS_MOLLWEIDE = "ESRI:54009"   # Mollweide: el CRS nativo de GHSL (equivalente en área)
CRS_METRICO = "EPSG:5347"      # POSGAR 2007 / Argentina faja 6 (metros) para áreas locales
""")

# ---------------------------------------------------------------- AOI
md(r"""
## 1. Área de estudio

Trabajamos sobre el **casco urbano fundacional** de La Plata: la famosa cuadrícula de
~5×5 km con sus diagonales. Lo definimos con una caja envolvente (bounding box) simple.

> **Para el Gran La Plata.** Si tu colega necesita el aglomerado ampliado (Gran La Plata:
> La Plata + Berisso + Ensenada) en lugar del casco, sólo hay que **reemplazar la caja**
> por un área mayor, o leer un polígono del partido desde un archivo. Todo el resto del
> cuaderno funciona igual —sólo cambia lo que se transfiere. Ejemplo comentado abajo.
""")

code(r"""
# Casco urbano de La Plata (lon/lat en WGS84)
XMIN, YMIN, XMAX, YMAX = -57.99, -34.945, -57.91, -34.885

# --- Alternativa: Gran La Plata a partir de un polígono propio ---
# gran_la_plata = gpd.read_file("gran_la_plata.geojson").to_crs(CRS_WGS84)
# XMIN, YMIN, XMAX, YMAX = gran_la_plata.total_bounds

aoi = gpd.GeoDataFrame(geometry=[shbox(XMIN, YMIN, XMAX, YMAX)], crs=CRS_WGS84)
area_aoi_m2 = aoi.to_crs(CRS_METRICO).area.iloc[0]
print(f"Área de estudio: {area_aoi_m2 / 1e6:.1f} km²")
""")

# ---------------------------------------------------------------- GBA
md(r"""
## 2. GlobalBuildingAtlas LOD1 — un edificio a la vez

El GlobalBuildingAtlas (TU Múnich) da, para **cada edificio**, su huella y una **altura
estimada**. Está publicado como **GeoParquet** en Source Cooperative, partido en teselas
de 5°×5°. La Plata cae en la tesela `w060_s30_w055_s35.parquet`.

Abajo, la parte importante: consultamos el archivo **remoto** con DuckDB y filtramos por
la columna `bbox`. DuckDB usa esa columna para **saltarse los bloques** que no tocan La
Plata; sólo viajan por la red los edificios del casco (unos MB), no el ~1 GB de la tesela.
""")

code(r'''
GBA_TILE = ("https://data.source.coop/tge-labs/"
            "globalbuildingatlas-lod1/w060_s30_w055_s35.parquet")
GBA_CACHE = DATA / "edificios_la_plata_gba.parquet"

if GBA_CACHE.exists():
    edificios = gpd.read_parquet(GBA_CACHE)
else:
    con = duckdb.connect()
    for cmd in ["INSTALL httpfs", "LOAD httpfs", "SET s3_region='us-west-2'"]:
        con.execute(cmd)

    # *** Acceso optimizado para la nube: el filtro sobre `bbox` hace el trabajo. ***
    df = con.execute(f"""
        SELECT height, geometry
        FROM read_parquet('{GBA_TILE}')
        WHERE bbox.xmax >= {XMIN} AND bbox.xmin <= {XMAX}
          AND bbox.ymax >= {YMIN} AND bbox.ymin <= {YMAX}
    """).fetchdf()

    df["geometry"] = gpd.GeoSeries.from_wkb(df["geometry"].apply(bytes))
    edificios = gpd.GeoDataFrame(df, geometry="geometry", crs=CRS_WGS84)
    # El filtro por bbox es a nivel de bloque (aproximado); recortamos al AOI exacto.
    edificios = edificios[edificios.intersects(aoi.geometry.iloc[0])].copy()
    edificios.to_parquet(GBA_CACHE)

edificios["height"] = edificios["height"].fillna(0).clip(lower=0)
print(f"Edificios en el casco de La Plata: {len(edificios):,}")
print(f"Altura media: {edificios['height'].mean():.1f} m | máxima: {edificios['height'].max():.1f} m")
edificios.head(3)
''')

md(r"""
> **Comparación.** Sin el filtro por `bbox`, leer esta tesela obliga a traer sus millones
> de edificios; a escala global serían **2.700 millones**. El filtro convierte una
> descarga de gigabytes en una de megabytes. Guardamos el subconjunto en `data/` para no
> repetir la consulta.
""")

# ---------------------------------------------------------------- GHSL
md(r"""
## 3. GHSL GHS-BUILT-H — altura media por celda de 100 m

El **Global Human Settlement Layer** del Centro Común de Investigación (JRC) estima la
**altura de lo edificado** en una grilla global de 100 m para el año 2018. Vienen dos
variantes:

- **ANBH** (*Average Net Building Height*): altura media **sólo sobre la superficie
  construida** de la celda.
- **AGBH** (*Average Gross Building Height*): altura media sobre **toda** la celda. Como
  promedia sobre los 100×100 m completos, `AGBH × área_de_celda` = **volumen construido**
  de la celda. Usamos AGBH porque nos permite comparar volúmenes con el GlobalBuildingAtlas.

Es un **GeoTIFF** en proyección Mollweide (`ESRI:54009`), partido en teselas de 1.000 km.
La Plata cae en la tesela `R14_C13`. No es un COG "oficial", pero la tesela pesa ~5 MB, así
que la bajamos **una vez** y recortamos al AOI con `rioxarray` —mucho más liviano que el
mosaico global.
""")

code(r"""
GHSL_URL = ("https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/"
            "GHS_BUILT_H_GLOBE_R2023A/GHS_BUILT_H_AGBH_E2018_GLOBE_R2023A_54009_100/"
            "V1-0/tiles/GHS_BUILT_H_AGBH_E2018_GLOBE_R2023A_54009_100_V1_0_R14_C13.zip")
GHSL_ZIP = DATA / "ghsl_agbh_R14_C13.zip"

if not GHSL_ZIP.exists():
    r = requests.get(GHSL_URL, timeout=180)
    r.raise_for_status()
    GHSL_ZIP.write_bytes(r.content)

with zipfile.ZipFile(GHSL_ZIP) as z:
    tif_name = next(n for n in z.namelist() if n.endswith(".tif"))
    z.extract(tif_name, DATA)
tif_path = DATA / tif_name

# Abrimos el ráster, recortamos al AOI (reproyectado a Mollweide) y quedan sólo las celdas útiles.
ghsl = rioxarray.open_rasterio(tif_path, masked=True).squeeze()
aoi_moll = aoi.to_crs(CRS_MOLLWEIDE)
ghsl_clip = ghsl.rio.clip(aoi_moll.geometry, aoi_moll.crs, drop=True)

# Convertimos las celdas (>0) a polígonos cuadrados de 100 m, con su valor AGBH.
CELL = 100.0
xs, ys, arr = ghsl_clip.x.values, ghsl_clip.y.values, ghsl_clip.values
poligonos, valores = [], []
for i, yc in enumerate(ys):
    for j, xc in enumerate(xs):
        v = arr[i, j]
        if np.isfinite(v) and v > 0:
            poligonos.append(shbox(xc - CELL / 2, yc - CELL / 2, xc + CELL / 2, yc + CELL / 2))
            valores.append(float(v))

celdas = gpd.GeoDataFrame({"agbh": valores}, geometry=poligonos, crs=CRS_MOLLWEIDE)
print(f"Celdas de 100 m con edificación: {len(celdas):,}")
print(f"AGBH media: {celdas['agbh'].mean():.1f} m | máxima: {celdas['agbh'].max():.1f} m")
""")

# ---------------------------------------------------------------- Viz
md(r"""
## 4. Visualización interactiva en 3D (lonboard)

`lonboard` dibuja geometrías directamente sobre deck.gl, así que podemos **extruir** los
edificios por su altura sin salir del cuaderno y con buen rendimiento incluso con cientos
de miles de polígonos. Usamos una **escala de color común** (0–20 m) para que los dos
mapas sean comparables a simple vista.
""")

code(r"""
VMAX = 20.0  # metros; tope de la escala de color, compartido por ambos mapas
CENTRO = {"longitude": (XMIN + XMAX) / 2, "latitude": (YMIN + YMAX) / 2,
          "zoom": 13.5, "pitch": 55, "bearing": 20}

def colores(valores, vmax=VMAX):
    v = np.clip(np.asarray(valores, dtype="float64") / vmax, 0, 1)
    return apply_continuous_cmap(v, mpl.colormaps["viridis"])
""")

md("### 4.1 GlobalBuildingAtlas — cada edificio extruido por su altura")
code(r"""
capa_gba = PolygonLayer.from_geopandas(
    edificios,
    extruded=True,
    get_elevation=edificios["height"].to_numpy().astype("float32"),
    get_fill_color=colores(edificios["height"]),
    opacity=0.9,
    pickable=True,
)
Map(capa_gba, view_state=CENTRO)
""")

md("### 4.2 GHSL — cada celda de 100 m extruida por su altura media bruta (AGBH)")
code(r"""
celdas_wgs = celdas.to_crs(CRS_WGS84)
capa_ghsl = PolygonLayer.from_geopandas(
    celdas_wgs,
    extruded=True,
    get_elevation=celdas_wgs["agbh"].to_numpy().astype("float32"),
    get_fill_color=colores(celdas_wgs["agbh"]),
    opacity=0.85,
    pickable=True,
)
Map(capa_ghsl, view_state=CENTRO)
""")

# ---------------------------------------------------------------- Comparación
md(r"""
## 5. Comparación y rango de estimación

Para comparar "manzana a manzana" llevamos ambas fuentes a la **misma unidad**: metros
cúbicos de construcción por metro cuadrado de suelo (m³/m²), que en una celda de 100 m
equivale a la **altura bruta media** (AGBH).

- **GlobalBuildingAtlas:** volumen de cada edificio = huella × altura. Lo sumamos por
  celda de 100 m y dividimos por el área de la celda.
- **GHSL:** el AGBH ya está en esas unidades.

Como Mollweide **preserva el área**, cada celda mide exactamente 100×100 = 10.000 m².
""")

code(r"""
# Volumen por edificio (en Mollweide, equivalente en área -> alineado con la grilla GHSL)
edi_m = edificios.to_crs(CRS_MOLLWEIDE)
edi_m["volumen"] = edi_m.geometry.area * edi_m["height"].to_numpy()

CELL_AREA = CELL * CELL  # 10.000 m²
celdas["volumen_ghsl"] = celdas["agbh"] * CELL_AREA

# Sumar el volumen GBA dentro de cada celda GHSL (por punto representativo del edificio)
puntos = gpd.GeoDataFrame(
    {"volumen": edi_m["volumen"].to_numpy()},
    geometry=edi_m.representative_point(), crs=CRS_MOLLWEIDE,
)
grilla = celdas.reset_index(names="cell_id")[["cell_id", "geometry"]]
union = gpd.sjoin(puntos, grilla, predicate="within")
vol_gba_celda = union.groupby("cell_id")["volumen"].sum()
celdas["volumen_gba"] = celdas.index.map(vol_gba_celda).fillna(0.0)
celdas["agbh_gba"] = celdas["volumen_gba"] / CELL_AREA

vol_gba = float(edi_m["volumen"].sum())
vol_ghsl = float(celdas["volumen_ghsl"].sum())
lo, hi = sorted([vol_gba, vol_ghsl])

resumen = pd.DataFrame({
    "GlobalBuildingAtlas": [
        len(edificios),
        edi_m.geometry.area.sum() / 1e6,
        vol_gba / 1e6,
        (vol_gba / area_aoi_m2),
        (vol_gba / 3.0) / area_aoi_m2,
    ],
    "GHSL GHS-BUILT-H": [
        int((celdas["agbh"] > 0).sum()),
        np.nan,
        vol_ghsl / 1e6,
        (vol_ghsl / area_aoi_m2),
        (vol_ghsl / 3.0) / area_aoi_m2,
    ],
}, index=[
    "Unidades (edificios / celdas)",
    "Superficie de huella (km²)",
    "Volumen construido (millones m³)",
    "Densidad volumétrica media (m³/m²)",
    "FAR aprox. (piso de 3 m ÷ área)",
])
print(f"Rango de volumen construido en el casco: "
      f"{lo/1e6:.0f}–{hi/1e6:.0f} millones de m³ "
      f"(las dos fuentes difieren en un factor de {hi/lo:.1f}×)")
resumen.round(2)
""")

md(r"""
Las dos estimaciones **acotan un rango** en vez de dar un único número: eso es lo honesto
con datos globales modelados. Veamos cuánto coinciden **espacialmente**, celda por celda.
""")

code(r"""
ambas = celdas[(celdas["agbh"] > 0) & (celdas["agbh_gba"] > 0)]
corr = ambas["agbh"].corr(ambas["agbh_gba"])

fig, ax = plt.subplots(figsize=(6, 6))
ax.scatter(ambas["agbh_gba"], ambas["agbh"], s=6, alpha=0.25, color="#2b8cbe")
lim = max(ambas["agbh"].max(), ambas["agbh_gba"].max())
ax.plot([0, lim], [0, lim], "--", color="#d7301f", lw=1, label="línea 1:1")
ax.set_xlabel("GlobalBuildingAtlas — AGBH por celda (m³/m²)")
ax.set_ylabel("GHSL — AGBH por celda (m³/m²)")
ax.set_title(f"Concordancia por celda de 100 m (r = {corr:.2f})")
ax.legend()
plt.tight_layout()
plt.show()
""")

# ---------------------------------------------------------------- Cierre
md(r"""
## 6. Lecturas, límites y cómo escalar

**Cómo interpretarlo.** Las dos fuentes coinciden en *dónde* está lo más denso (correlación
espacial positiva) pero difieren en la *magnitud* del volumen. Ninguna es "la verdad": son
estimaciones globales con métodos distintos. Reportar el **rango** entre ambas es más
sincero que elegir una sola.

**Límites a tener en cuenta:**

- **GlobalBuildingAtlas:** las alturas están **modeladas** a partir de imágenes satelitales
  (error cuadrático medio de ~1,5–8,9 m según el continente). Licencia **CC BY-NC 4.0**
  (uso no comercial con atribución).
- **GHSL GHS-BUILT-H:** es un promedio a 100 m para la **época 2018**; suaviza la variación
  fina dentro de cada celda.

**Escalar al Gran La Plata.** Cambiá la caja `XMIN, YMIN, XMAX, YMAX` (o cargá un polígono
del aglomerado) en la sección 1. Si el área nueva cruza el borde de una tesela de GHSL,
sumá la tesela vecina (`R13_C13` al norte, `R14_C12` al oeste); el GlobalBuildingAtlas se
resuelve solo con el filtro `bbox` sobre la(s) tesela(s) que corresponda(n).
""")

md(r"""
## Fuentes y citas

**GHSL GHS-BUILT-H (alturas de edificación):**
Pesaresi, M.; Politis, P. (2023). *GHS-BUILT-H R2023A — GHS building height, derived from
AW3D30, SRTM30, and Sentinel2 composite (2018).* European Commission, Joint Research Centre
(JRC). DOI: [10.2905/85005901-3A49-48DD-9D19-6261354F56FE](https://doi.org/10.2905/85005901-3A49-48DD-9D19-6261354F56FE).
Producto: `GHS_BUILT_H_AGBH_E2018_GLOBE_R2023A_54009_100`.
Portal: <https://human-settlement.emergency.copernicus.eu/ghs_buH2023.php>

**GlobalBuildingAtlas LOD1 (edificios + alturas):**
Zhu, X. X.; Chen, S.; Zhang, F.; Shi, Y.; Wang, Y. (2025). *GlobalBuildingAtlas: an open
global and complete dataset of building polygons, heights and LoD1 3D models.* Earth System
Science Data, 17(12), 6647–6668. DOI: [10.5194/essd-17-6647-2025](https://doi.org/10.5194/essd-17-6647-2025).
Datos (copia GeoParquet): TGE Labs en Source Cooperative,
<https://source.coop/tge-labs/globalbuildingatlas-lod1> (CC BY-NC 4.0).

*Cuaderno preparado por Nissim Lebovits — [datos a escala humana](https://nlebovits.github.io/datos-escala-humana/).*
""")

nb["cells"] = cells
nb["metadata"] = {
    "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
    "language_info": {"name": "python"},
}
nbf.write(nb, "la-plata-densidad.ipynb")
print("escrito la-plata-densidad.ipynb con", len(cells), "celdas")
