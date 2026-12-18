# GeoForge GIS v0.2

A local-first geospatial workbench for satellite rasters, DEMs and vector data.

## New in this phase
- Raster processing: NDVI, slope, aspect, hillshade, threshold reclassification, raster clipping by polygon.
- Vector processing: buffer, reproject, dissolve, area/length, clip, intersection, union and spatial join.
- Zonal statistics: per-polygon count, min, max, mean and sum exported as CSV.
- Export center: vector outputs are generated as GeoJSON, GeoPackage and zipped Shapefile. Raster outputs are GeoTIFF, plus COG where the installed GDAL driver supports it.
- Layer statistics and improved layer metadata.
- Switchable street, satellite and terrain basemaps.
- 2D Leaflet map and Cesium 3D globe.

## Run on Windows
For the smoothest geospatial dependency installation, use Miniforge/Conda:
```bash
conda create -n geoforge python=3.11 -c conda-forge
conda activate geoforge
conda install -c conda-forge rasterio geopandas pyproj shapely scipy pillow fastapi uvicorn python-multipart pandas
python -m uvicorn app.main:app --reload --port 9000
```
Open http://127.0.0.1:9000

## Docker
```bash
docker compose up --build
```
When using Docker Compose, open http://127.0.0.1:9000.

## Supported input files
- Raster: GeoTIFF / TIFF
- Vector: GeoJSON / JSON, zipped Shapefile, GeoPackage, SHP

For Shapefile upload, use a ZIP containing `.shp`, `.shx`, `.dbf`, and preferably `.prj`.
Large files may need a higher `MAX_UPLOAD_MB` value and more memory.

## Analysis API
`POST /api/analyze/{layer_id}` with JSON:
- `{"operation":"ndvi","red_band":3,"nir_band":4}`
- `{"operation":"slope","z_factor":1}`
- `{"operation":"hillshade","azimuth":315,"altitude":45}`
- `{"operation":"reclassify","threshold":0.3}`
- `{"operation":"clip_raster","mask_layer":"VECTOR_LAYER_ID"}`
- `{"operation":"buffer","distance":250}`
- `{"operation":"clip","mask_layer":"VECTOR_LAYER_ID"}`
- `{"operation":"intersection","overlay_layer":"OTHER_VECTOR_ID"}`
- `{"operation":"union","overlay_layer":"OTHER_VECTOR_ID"}`
- `{"operation":"spatial_join","overlay_layer":"OTHER_VECTOR_ID","predicate":"intersects"}`

Zonal statistics:
`POST /api/zonal-stats/{raster_layer_id}/{polygon_layer_id}`

Layer statistics:
`GET /api/layers/{layer_id}/statistics`

## Notes and limitations
This is a functional development build, not a production hosted GIS. Processing runs synchronously in the API process, so large scenes can block requests or exhaust memory. The current terrain slope/aspect implementation assumes projected raster coordinates and elevation units that are compatible; reproject and scale inputs appropriately before interpreting results. NDVI band indices must match the uploaded product's band order. The 3D view currently provides an interactive globe and Cesium scene, not a draped 3D terrain mesh generated from uploaded DEMs.

For production: add authentication, per-user workspaces, background workers (Celery/RQ), job status, object storage, PostGIS, STAC imagery discovery, COG tile serving, quotas, audit logs, request throttling, and secure deployment configuration. External basemap services have their own terms and usage limits.
