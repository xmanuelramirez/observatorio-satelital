"""Zonas de la regla vieja en las ventanas del dictamen del 30/10, como las midió el juez
(juez-2026-10-30-obra-nueva/lib.py: T13QHD, EPSG:32613, 20 m, pares de una fecha, la escena de menos nube),
para repetir la condición 7 con el código congelado (condición 22)."""
import json, os
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.warp import transform_geom
from rasterio.windows import from_bounds
from scipy import ndimage
import obra_mensual_comun as om

VENT = [("2025-10-15", "2025-11-09", 773.0), ("2025-11-16", "2025-12-19", 357.7), ("2025-11-19", "2025-12-19", 306.0),
        ("2025-12-19", "2026-01-23", 161.2), ("2026-01-23", "2026-02-27", 43.0)]
RES = 20.0; HA = RES * RES / 1e4


class _M:
    def __init__(self):
        self.crs = "EPSG:32613"
        g = json.load(open(om.CAPAS / "LIMITE_URBANO.geojson", encoding="utf-8"))
        gs = [transform_geom("EPSG:4326", self.crs, f["geometry"]) for f in g["features"]]
        pts = []

        def b(c):
            if isinstance(c[0], (int, float)): pts.append(c[:2])
            else:
                for k in c: b(k)
        for x in gs: b(x["coordinates"])
        p = np.array(pts)
        self.X0 = np.floor(p[:, 0].min() / RES) * RES - RES; self.X1 = np.ceil(p[:, 0].max() / RES) * RES + RES
        self.Y0 = np.floor(p[:, 1].min() / RES) * RES - RES; self.Y1 = np.ceil(p[:, 1].max() / RES) * RES + RES
        self.W = int(round((self.X1 - self.X0) / RES)); self.H = int(round((self.Y1 - self.Y0) / RES))
        self.tr = rasterio.transform.from_origin(self.X0, self.Y1, RES, RES)
        self.dentro = rasterize([(x, 1) for x in gs], out_shape=(self.H, self.W), transform=self.tr, fill=0, dtype="uint8").astype(bool)


M13 = _M()
CACHE = om.CACHE / "c7"
CACHE.mkdir(exist_ok=True)


def _leer(it):
    f = CACHE / (it["id"] + ".npz")
    if f.exists():
        z = np.load(f); return {k: z[k] for k in z.files}
    out = {}
    for b in ["red", "nir", "green", "swir16", "scl"]:
        a = it["assets"][b]; rb = a.get("raster:bands", [{}])[0]
        with rasterio.open(a["href"]) as ds:
            win = from_bounds(M13.X0, M13.Y0, M13.X1, M13.Y1, ds.transform)
            rs = Resampling.nearest if b == "scl" else Resampling.average
            arr = ds.read(1, window=win, out_shape=(M13.H, M13.W), resampling=rs, boundless=True, fill_value=0).astype("float32")
        if b == "scl": out[b] = arr.astype("uint8")
        else:
            v = arr * rb.get("scale", 1) + rb.get("offset", 0); v[arr == 0] = np.nan; out[b] = v
    nd = lambda a, b: (a - b) / (a + b)
    ok = ~np.isin(out["scl"], om.MALAS) & M13.dentro
    r = {"ndvi": nd(out["nir"], out["red"]), "ndbi": nd(out["swir16"], out["nir"]), "mndwi": nd(out["green"], out["swir16"])}
    for k in r: r[k] = np.where(ok, r[k], np.nan).astype("float32")
    r["ok"] = ok & np.isfinite(r["ndvi"]) & np.isfinite(r["ndbi"]) & np.isfinite(r["mndwi"])
    np.savez_compressed(f, **r)
    return r


def zonas_viejas(items, a, b):
    def it(d):
        c = [i for i in items if i["properties"]["datetime"][:10] == d and "13QHD" in i["id"]]
        return min(c, key=lambda i: i["properties"]["eo:cloud_cover"])
    A, B = _leer(it(a)), _leer(it(b))
    comp = A["ok"] & B["ok"]
    mm = comp & ((B["ndbi"] - A["ndbi"]) >= 0.08) & (B["ndvi"] <= 0.3) & ~(B["mndwi"] >= 0)
    lab, n = ndimage.label(mm, structure=np.ones((3, 3)))
    cnt = np.bincount(lab.ravel()); keep = np.where(cnt >= int(np.ceil(1.0 / HA)))[0]; keep = keep[keep > 0]
    lab2, _ = ndimage.label(np.isin(lab, keep), structure=np.ones((3, 3)))
    return lab2
