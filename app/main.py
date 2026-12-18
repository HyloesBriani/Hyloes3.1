from __future__ import annotations
import io, json, os, uuid, zipfile, tempfile
from pathlib import Path
from typing import Any
import numpy as np
import rasterio
from rasterio.mask import mask as raster_mask
from rasterio.enums import Resampling
from scipy.ndimage import sobel
import geopandas as gpd
import pandas as pd
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from PIL import Image

BASE = Path(os.getenv("WORKSPACE", "./workspace")).resolve()
UP, OUT = BASE / "uploads", BASE / "outputs"
UP.mkdir(parents=True, exist_ok=True); OUT.mkdir(parents=True, exist_ok=True)
MAX_MB = int(os.getenv("MAX_UPLOAD_MB", "250"))
app = FastAPI(title="GeoForge GIS", version="0.2.0")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")

class Analysis(BaseModel):
    operation: str
    distance: float = Field(100, gt=0)
    crs: str = "EPSG:4326"
    by: str | None = None
    red_band: int = 3
    nir_band: int = 4
    z_factor: float = 1.0
    azimuth: float = 315
    altitude: float = 45
    mask_layer: str | None = None
    threshold: float = 0.3
    predicate: str = "intersects"
    overlay_layer: str | None = None

def find_layer(lid: str) -> Path:
    matches = list(UP.glob(f"{lid}__*"))
    if not matches: raise HTTPException(404, "Layer not found")
    return matches[0]

def is_raster(p: Path) -> bool: return p.suffix.lower() in {".tif", ".tiff"}
def read_vector(p: Path) -> gpd.GeoDataFrame:
    if p.suffix.lower() == ".zip": return gpd.read_file(f"zip://{p}")
    return gpd.read_file(p)

def layer_info(p: Path, lid: str) -> dict[str, Any]:
    if is_raster(p):
        with rasterio.open(p) as d:
            b=d.bounds
            return {"id":lid,"name":p.name.split("__",1)[-1],"kind":"raster","crs":str(d.crs) if d.crs else None,
                    "bounds":[b.left,b.bottom,b.right,b.top],"width":d.width,"height":d.height,"bands":d.count,
                    "dtype":d.dtypes[0],"nodata":d.nodata,"resolution":[abs(d.transform.a),abs(d.transform.e)]}
    g=read_vector(p); bounds=g.to_crs(4326).total_bounds if g.crs else g.total_bounds
    return {"id":lid,"name":p.name.split("__",1)[-1],"kind":"vector","crs":str(g.crs) if g.crs else None,
            "bounds":bounds.tolist(),"features":len(g),"geometry_types":list(map(str,g.geom_type.unique())),
            "fields":[str(c) for c in g.columns if c!="geometry"]}

def new_output(lid: str, op: str, ext: str) -> Path:
    return OUT / f"{lid}_{op}_{uuid.uuid4().hex[:6]}{ext}"

def write_vector_formats(g: gpd.GeoDataFrame, lid: str, op: str) -> list[dict]:
    made=[]
    geo=new_output(lid,op,".geojson"); g.to_file(geo,driver="GeoJSON"); made.append(geo)
    gpkg=new_output(lid,op,".gpkg"); g.to_file(gpkg,layer="result",driver="GPKG"); made.append(gpkg)
    shp=new_output(lid,op,"_shapefile.zip")
    with tempfile.TemporaryDirectory() as td:
        folder=Path(td)/"shape"; folder.mkdir()
        g.to_file(folder/"result.shp",driver="ESRI Shapefile",encoding="UTF-8")
        with zipfile.ZipFile(shp,"w",zipfile.ZIP_DEFLATED) as z:
            for f in folder.iterdir(): z.write(f,f.name)
    made.append(shp)
    return [{"name":p.name,"url":f"/api/download/{p.name}","format":p.suffix.lstrip(".")} for p in made]

def write_raster(arr, profile, lid, op):
    profile=profile.copy(); profile.update(driver="GTiff",dtype="float32",count=1,nodata=-9999,compress="deflate",tiled=True)
    dest=new_output(lid,op,".tif")
    with rasterio.open(dest,"w",**profile) as d: d.write(np.where(np.isfinite(arr),arr,-9999).astype("float32"),1)
    made=[{"name":dest.name,"url":f"/api/download/{dest.name}","format":"GeoTIFF"}]
    # Create a cloud-optimized GeoTIFF when supported by the installed GDAL.
    cog=new_output(lid,op,"_cog.tif")
    try:
        from rasterio.shutil import copy as rio_copy
        rio_copy(dest,cog,driver="COG",compress="DEFLATE",overview_resampling="AVERAGE")
        made.append({"name":cog.name,"url":f"/api/download/{cog.name}","format":"COG"})
    except Exception:
        cog.unlink(missing_ok=True)
    return made

@app.get("/")
def home(): return FileResponse(Path(__file__).parent/"static"/"index.html")
@app.get("/api/health")
def health(): return {"status":"ok","app":"GeoForge GIS","version":"0.2.0","max_upload_mb":MAX_MB}
@app.get("/api/layers")
def layers():
    out=[]
    for p in UP.iterdir():
        if p.is_file() and "__" in p.name:
            try: out.append(layer_info(p,p.name.split("__",1)[0]))
            except Exception: pass
    return out
@app.post("/api/upload")
async def upload(file: UploadFile=File(...)):
    name=Path(file.filename or "data").name.replace(" ","_"); ext=Path(name).suffix.lower()
    if ext not in {".tif",".tiff",".geojson",".json",".zip",".gpkg",".shp"}: raise HTTPException(400,"Supported: GeoTIFF, GeoJSON, zipped Shapefile, GeoPackage, SHP")
    raw=await file.read()
    if len(raw)>MAX_MB*1024*1024: raise HTTPException(413,f"File exceeds {MAX_MB} MB")
    lid=uuid.uuid4().hex[:10]; dest=UP/f"{lid}__{name}"; dest.write_bytes(raw)
    try: return layer_info(dest,lid)
    except Exception as e: dest.unlink(missing_ok=True); raise HTTPException(400,f"Cannot read geospatial file: {e}")

@app.get("/api/layers/{lid}/preview")
def preview(lid: str):
    p=find_layer(lid)
    if not is_raster(p):
        g=read_vector(p)
        if g.crs: g=g.to_crs(4326)
        return JSONResponse(json.loads(g.to_json()))
    with rasterio.open(p) as d:
        scale=min(1,1000/max(d.width,d.height)); w=max(1,int(d.width*scale)); h=max(1,int(d.height*scale))
        a=d.read(1,out_shape=(h,w),masked=True); vals=a.compressed()
        lo,hi=np.percentile(vals,[2,98]) if vals.size else (0,1)
        gray=(np.clip((a.filled(lo)-lo)/(hi-lo if hi>lo else 1),0,1)*255).astype("uint8")
        buf=io.BytesIO(); Image.fromarray(gray).save(buf,format="PNG")
        bounds=[d.bounds.left,d.bounds.bottom,d.bounds.right,d.bounds.top]
        return Response(buf.getvalue(),media_type="image/png",headers={"X-Raster-Bounds":json.dumps(bounds),"X-Raster-Crs":str(d.crs or "")})

@app.get("/api/layers/{lid}/statistics")
def statistics(lid: str):
    p=find_layer(lid)
    if is_raster(p):
        with rasterio.open(p) as d:
            stats=[]
            for i in range(1,d.count+1):
                a=d.read(i,masked=True).compressed()
                stats.append({"band":i,"min":float(np.nanmin(a)) if a.size else None,"max":float(np.nanmax(a)) if a.size else None,
                              "mean":float(np.nanmean(a)) if a.size else None,"std":float(np.nanstd(a)) if a.size else None})
            return {"kind":"raster","bands":stats}
    g=read_vector(p)
    numeric=g.select_dtypes(include="number").describe().replace({np.nan:None}).to_dict()
    return {"kind":"vector","feature_count":len(g),"geometry_types":g.geom_type.value_counts().to_dict(),"numeric_fields":numeric}

@app.post("/api/analyze/{lid}")
def analyze(lid: str, j: Analysis):
    p=find_layer(lid); op=j.operation.lower().strip()
    try:
        if is_raster(p):
            with rasterio.open(p) as d:
                profile=d.profile.copy()
                if op=="ndvi":
                    if min(j.red_band,j.nir_band)<1 or max(j.red_band,j.nir_band)>d.count: raise ValueError("Band number outside raster band count")
                    red=d.read(j.red_band).astype("float32"); nir=d.read(j.nir_band).astype("float32"); den=nir+red
                    arr=np.divide(nir-red,den,out=np.zeros_like(den),where=den!=0).clip(-1,1)
                elif op in {"slope","aspect","hillshade"}:
                    z=d.read(1).astype("float32")*j.z_factor
                    gx=sobel(z,axis=1,mode="nearest")/(8*abs(d.transform.a)); gy=sobel(z,axis=0,mode="nearest")/(8*abs(d.transform.e))
                    slope=np.arctan(np.hypot(gx,gy))
                    if op=="slope": arr=np.degrees(slope)
                    elif op=="aspect": arr=(np.degrees(np.arctan2(-gx,gy))+360)%360
                    else:
                        az=np.radians(j.azimuth); alt=np.radians(j.altitude); asp=np.arctan2(-gx,gy)
                        arr=np.clip(np.sin(alt)*np.cos(slope)+np.cos(alt)*np.sin(slope)*np.cos(az-asp),0,1)
                elif op=="reclassify":
                    a=d.read(1).astype("float32"); arr=np.where(a>=j.threshold,1,0).astype("float32")
                elif op=="clip_raster":
                    if not j.mask_layer: raise ValueError("Choose a vector mask layer")
                    mask_g=read_vector(find_layer(j.mask_layer))
                    if not mask_g.crs: raise ValueError("Mask layer has no CRS")
                    mask_g=mask_g.to_crs(d.crs)
                    data, transform=raster_mask(d,mask_g.geometry, crop=True, filled=True, nodata=-9999)
                    profile.update(height=data.shape[1],width=data.shape[2],transform=transform)
                    arr=data[0].astype("float32")
                else: raise ValueError("Raster tools: ndvi, slope, aspect, hillshade, reclassify, clip_raster")
                outputs=write_raster(arr,profile,lid,op)
            return {"operation":op,"outputs":outputs,"message":"Raster processing completed"}
        g=read_vector(p)
        if op=="buffer":
            if not g.crs: raise ValueError("Vector data needs a CRS")
            metric=g.to_crs(g.estimate_utm_crs()) if g.crs.is_geographic else g.copy()
            result=metric.copy(); result.geometry=metric.geometry.buffer(j.distance); result=result.to_crs(g.crs)
        elif op=="reproject": result=g.to_crs(j.crs)
        elif op=="dissolve": result=g.dissolve(by=j.by) if j.by and j.by in g.columns else g.dissolve()
        elif op=="area_length":
            if not g.crs: raise ValueError("Vector data needs a CRS")
            metric=g.to_crs(g.estimate_utm_crs()) if g.crs.is_geographic else g.copy()
            result=g.copy(); result["area_m2"]=metric.area.values; result["length_m"]=metric.length.values
        elif op=="clip":
            if not j.mask_layer: raise ValueError("Choose a polygon mask layer")
            mask_g=read_vector(find_layer(j.mask_layer))
            if not g.crs or not mask_g.crs: raise ValueError("Both layers need a CRS")
            result=gpd.clip(g,mask_g.to_crs(g.crs))
        elif op in {"intersection","union"}:
            if not j.overlay_layer: raise ValueError("Choose a second vector layer")
            other=read_vector(find_layer(j.overlay_layer))
            if not g.crs or not other.crs: raise ValueError("Both layers need a CRS")
            other=other.to_crs(g.crs)
            result=gpd.overlay(g,other,how=op,keep_geom_type=False)
        elif op=="spatial_join":
            if not j.overlay_layer: raise ValueError("Choose a second vector layer")
            other=read_vector(find_layer(j.overlay_layer)).to_crs(g.crs)
            result=gpd.sjoin(g,other,how="left",predicate=j.predicate)
        else: raise ValueError("Vector tools: buffer, reproject, dissolve, area_length, clip, intersection, union, spatial_join")
        outputs=write_vector_formats(result,lid,op)
        return {"operation":op,"outputs":outputs,"message":"Vector processing completed","features":len(result)}
    except Exception as e:
        raise HTTPException(400,str(e))

@app.post("/api/zonal-stats/{raster_id}/{vector_id}")
def zonal_stats(raster_id: str, vector_id: str):
    rp=find_layer(raster_id); vp=find_layer(vector_id)
    if not is_raster(rp): raise HTTPException(400,"First layer must be a raster")
    zones=read_vector(vp)
    if zones.crs is None: raise HTTPException(400,"Zone layer needs a CRS")
    records=[]
    with rasterio.open(rp) as ds:
        zones=zones.to_crs(ds.crs)
        for idx,row in zones.iterrows():
            geom=[row.geometry]
            try:
                a,_=raster_mask(ds,geom,crop=True,filled=False)
                vals=a[0].compressed()
                vals=vals[np.isfinite(vals)]
                records.append({"feature_id":str(idx),"count":int(vals.size),
                    "min":float(vals.min()) if vals.size else None,"max":float(vals.max()) if vals.size else None,
                    "mean":float(vals.mean()) if vals.size else None,"sum":float(vals.sum()) if vals.size else None})
            except Exception:
                records.append({"feature_id":str(idx),"count":0,"min":None,"max":None,"mean":None,"sum":None})
    df=pd.DataFrame(records); dest=new_output(raster_id,"zonal_stats",".csv"); df.to_csv(dest,index=False)
    return {"output":dest.name,"download":f"/api/download/{dest.name}","rows":len(df)}

@app.get("/api/outputs")
def outputs():
    return [{"name":p.name,"url":f"/api/download/{p.name}","size":p.stat().st_size} for p in sorted(OUT.iterdir(),key=lambda x:x.stat().st_mtime,reverse=True) if p.is_file()]
@app.get("/api/download/{filename}")
def download(filename: str):
    p=OUT/Path(filename).name
    if not p.exists() or not p.is_file(): raise HTTPException(404,"Output not found")
    return FileResponse(p,filename=p.name)
