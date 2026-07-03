# Densidad edilicia en La Plata a partir de datos globales abiertos

> ⚠️ **Aviso importante.** Este proyecto fue generado **al 100 % con Claude (IA)**, con el
> único fin de ganar velocidad. **Puede contener errores** y **no ha sido revisado ni
> verificado de forma sustantiva.** Tomá los resultados como un punto de partida para
> explorar y adaptar —no como valores validados.

Cuaderno reproducible (en español) que estima el **volumen y la altura de lo construido**
en el casco urbano de La Plata comparando dos conjuntos de datos globales, gratuitos y
optimizados para la nube:

- **GHSL GHS-BUILT-H** (Comisión Europea / JRC) — altura media de edificación en una grilla
  de 100 m.
- **GlobalBuildingAtlas LOD1** (TU Múnich, vía Source Cooperative) — huella y altura de cada
  edificio.

El foco está en **cómo traer estos datos eficientemente** (filtro espacial sobre GeoParquet
con columna `bbox`; una sola tesela GeoTIFF de GHSL) y en obtener un **rango de estimación**
del volumen construido con dos métodos independientes, visualizado en 3D con
[lonboard](https://developmentseed.org/lonboard/).

## Ver el resultado

- **Página web:** `index.html` (renderizado con los mapas interactivos incluidos). Publicado
  vía GitHub Pages.
- **Cuaderno:** [`la-plata-densidad.ipynb`](la-plata-densidad.ipynb) — esto es lo que conviene
  compartir para que alguien lo ejecute y lo adapte.

## Ejecutar localmente

Requiere [uv](https://docs.astral.sh/uv/):

```bash
uv sync
uv run jupyter lab   # y abrir la-plata-densidad.ipynb
```

La primera ejecución descarga sólo el subconjunto de La Plata (unos MB) y lo cachea en
`data/`. Para regenerar el `.ipynb` desde el script fuente y volver a renderizar el HTML:

```bash
uv run python build_notebook.py
uv run jupyter nbconvert --to html --execute \
  --embed-images --output index.html \
  la-plata-densidad.ipynb
```

## Adaptar a otra área (p. ej. el Gran La Plata)

En la sección 1 del cuaderno, cambiá la caja `XMIN, YMIN, XMAX, YMAX` (o cargá un polígono
del aglomerado). Todo el resto funciona igual.

## Fuentes y licencias

- **GHSL GHS-BUILT-H R2023A** — Pesaresi, M.; Politis, P. (2023). European Commission, JRC.
  DOI [10.2905/85005901-3A49-48DD-9D19-6261354F56FE](https://doi.org/10.2905/85005901-3A49-48DD-9D19-6261354F56FE).
- **GlobalBuildingAtlas LOD1** — Zhu, X. X. *et al.* (2025). *Earth System Science Data*
  17(12), 6647–6668. DOI [10.5194/essd-17-6647-2025](https://doi.org/10.5194/essd-17-6647-2025).
  Copia GeoParquet: [tge-labs en Source Cooperative](https://source.coop/tge-labs/globalbuildingatlas-lod1)
  (**CC BY-NC 4.0** — uso no comercial con atribución). Las alturas son modeladas
  (RMSE ~1,5–8,9 m); las estimaciones son aproximadas.

Preparado por [Nissim Lebovits](https://nlebovits.github.io) · parte de
[datos a escala humana](https://nlebovits.github.io/datos-escala-humana/).
