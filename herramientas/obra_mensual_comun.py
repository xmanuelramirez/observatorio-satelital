"""
Mapa mensual de obra: piezas comunes (método 1.1 y dictamen del juez del 12/12/2026 sobre la v1.1).

Malla: T14QKJ, EPSG:32614, 20 m, alineada a múltiplos de 20 m (la malla nativa de las bandas de 20 m), sobre la caja del
municipio (public/capas/LIMITE.geojson). Nada de esto sale del equipo: el caché vive fuera de OneDrive y de git.

Fuente por mes (condición 1): c1 si tiene alguna fecha T14QKJ en el mes; si no, la colección vieja con
- sin desplazamiento (escala 0.0001, sin restar el +1000 declarado; herramientas/historia.ts:87),
- guarda del +1000 sin restar (percentil 0.1 del rojo mayor de 0.1; herramientas/guarda-escena.ts:32),
- una versión por escena, la de línea base mayor.
"""
from __future__ import annotations

import json
import os
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.warp import transform_geom
from rasterio.windows import from_bounds

os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".tif,.tiff")
os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "6")
os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "3")
os.environ.setdefault("GDAL_HTTP_MULTIRANGE", "YES")
os.environ.setdefault("GDAL_HTTP_MERGE_CONSECUTIVE_RANGES", "YES")
os.environ.setdefault("GDAL_CACHEMAX", "1024")

RAIZ = Path(__file__).resolve().parent.parent
CAPAS = RAIZ / "public" / "capas"
URBANIZADO = RAIZ / "salidas" / "urbanizado-por-periodo" / "urbanizado_primer_anio_2017_2023.tif"
CACHE = Path(os.environ.get("OBRA_MENSUAL_CACHE", Path.home() / ".cache" / "obra-mensual"))
CACHE.mkdir(parents=True, exist_ok=True)

CRS = "EPSG:32614"
RES = 20.0
HA = RES * RES / 1e4
MINCEL = int(np.ceil(1.0 / HA))  # 1 ha = 25 celdas
MALAS = [0, 1, 3, 8, 9, 10, 11]  # SCL: sin dato, saturado, sombra de nube, nube media, nube alta, cirro, nieve
C1 = "sentinel-2-c1-l2a"
VIEJA = "sentinel-2-l2a"
STAC = "https://earth-search.aws.element84.com/v1/search"
INDICES = ("ndvi", "ndbi", "mndwi", "ndti")
ESCALA = 10000.0
NODATA = -32768
NUBE_MAX = 90  # escenas con 90 % o más de nube en el mosaico no se leen


def _geoms(nombre: str):
    g = json.load(open(CAPAS / nombre, encoding="utf-8"))
    return [transform_geom("EPSG:4326", CRS, f["geometry"]) for f in g["features"]], g


def _puntos(gs):
    pts = []

    def b(c):
        if isinstance(c[0], (int, float)):
            pts.append(c[:2])
        else:
            for k in c:
                b(k)

    for g in gs:
        b(g["coordinates"])
    return np.array(pts)


class Malla:
    def __init__(self):
        gm, self.geo_mun = _geoms("LIMITE.geojson")
        gu, self.geo_urb = _geoms("LIMITE_URBANO.geojson")
        p = _puntos(gm)
        self.X0 = np.floor(p[:, 0].min() / RES) * RES - RES
        self.X1 = np.ceil(p[:, 0].max() / RES) * RES + RES
        self.Y0 = np.floor(p[:, 1].min() / RES) * RES - RES
        self.Y1 = np.ceil(p[:, 1].max() / RES) * RES + RES
        self.W = int(round((self.X1 - self.X0) / RES))
        self.H = int(round((self.Y1 - self.Y0) / RES))
        self.tr = rasterio.transform.from_origin(self.X0, self.Y1, RES, RES)
        self.mun = rasterize([(g, 1) for g in gm], out_shape=(self.H, self.W), transform=self.tr, fill=0, dtype="uint8").astype(bool)
        self.urb = rasterize([(g, 1) for g in gu], out_shape=(self.H, self.W), transform=self.tr, fill=0, dtype="uint8").astype(bool)
        bb = transform_geom(CRS, "EPSG:4326", {"type": "Polygon", "coordinates": [[(self.X0, self.Y0), (self.X1, self.Y0), (self.X1, self.Y1), (self.X0, self.Y1), (self.X0, self.Y0)]]})
        q = np.array(bb["coordinates"][0])
        self.bbox4326 = [float(q[:, 0].min()), float(q[:, 1].min()), float(q[:, 0].max()), float(q[:, 1].max())]

    def recorte_urbano(self):
        """Filas y columnas de la malla municipal que cubren la caja del límite urbano (más 20 m)."""
        r = np.flatnonzero(self.urb.any(axis=1)); c = np.flatnonzero(self.urb.any(axis=0))
        return slice(max(r[0] - 1, 0), r[-1] + 2), slice(max(c[0] - 1, 0), c[-1] + 2)

    def submalla(self, filas: slice, cols: slice):
        """Copia de la malla limitada a un recorte (misma alineación)."""
        import copy
        m = copy.copy(self)
        m.X0 = self.X0 + cols.start * RES; m.X1 = self.X0 + cols.stop * RES
        m.Y1 = self.Y1 - filas.start * RES; m.Y0 = self.Y1 - filas.stop * RES
        m.W = cols.stop - cols.start; m.H = filas.stop - filas.start
        m.tr = rasterio.transform.from_origin(m.X0, m.Y1, RES, RES)
        m.mun = self.mun[filas, cols]; m.urb = self.urb[filas, cols]
        m.padre = (filas, cols)
        return m

    def urbanizado(self):
        """Uso de suelo anual (Esri e Impact Observatory) a 20 m: 2017 = construido estable si las cuatro celdas de 10 m
        lo son; 1 = no construido a 2023 si las cuatro lo son; año Y si las cuatro tienen el mismo primer año; 0 si no."""
        f = CACHE / "urbanizado20.npy"
        if f.exists():
            return np.load(f)
        with rasterio.open(URBANIZADO) as ds:
            assert str(ds.crs) == CRS
            win = from_bounds(self.X0, self.Y0, self.X1, self.Y1, ds.transform)
            a = ds.read(1, window=win, out_shape=(self.H * 2, self.W * 2), boundless=True, fill_value=0, resampling=Resampling.nearest)
        b = a.reshape(self.H, 2, self.W, 2).transpose(0, 2, 1, 3).reshape(self.H, self.W, 4)
        igual = (b == b[..., :1]).all(axis=2)
        out = np.where(igual, b[..., 0], 0).astype("uint16")
        np.save(f, out)
        return out


def stac_buscar(col: str, bbox, a: str, b: str, campos=None):
    out = []
    body = {"collections": [col], "bbox": bbox, "datetime": f"{a}T00:00:00Z/{b}T23:59:59Z", "limit": 250}
    if campos:
        body["fields"] = campos
    while True:
        req = urllib.request.Request(STAC, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req, timeout=180))
        out += r["features"]
        nx = [l for l in r.get("links", []) if l["rel"] == "next"]
        if not nx:
            break
        body = {**body, **nx[0]["body"]} if nx[0].get("merge") else nx[0]["body"]
    return out


def es_t14qkj(i) -> bool:
    p = i["properties"]
    return "14QKJ" in i["id"] or p.get("grid:code") == "MGRS-14QKJ" or (
        p.get("mgrs:utm_zone") == 14 and p.get("mgrs:latitude_band") == "Q" and p.get("mgrs:grid_square") == "KJ")


def inventario(malla: Malla, refrescar=False):
    """Escenas T14QKJ de las dos colecciones, 2016-12 a 2026-12, con sus assets."""
    f = CACHE / "inventario.json"
    if f.exists() and not refrescar:
        return json.load(open(f))
    inv = {}
    for col in (C1, VIEJA):
        its = []
        for y in range(2016, 2027):
            its += stac_buscar(col, malla.bbox4326, "2016-12-01" if y == 2016 else f"{y}-01-01", f"{y}-12-31")
        inv[col] = [i for i in its if es_t14qkj(i)]
    json.dump(inv, open(f, "w"))
    return inv


def legible(i) -> bool:
    return all(i["assets"].get(b, {}).get("href", "").startswith("https") for b in ("red", "green", "nir", "swir16", "swir22", "scl"))


def una_por_fecha(items):
    """Una versión por escena: misma fecha, la de línea base mayor, solo las que se leen por https."""
    d = {}
    for i in items:
        if "assets" in i and not legible(i):
            continue
        k = i["properties"]["datetime"][:10]
        bl = i["properties"].get("s2:processing_baseline") or ""
        if k not in d or bl > (d[k]["properties"].get("s2:processing_baseline") or ""):
            d[k] = i
    return [d[k] for k in sorted(d)]


def meses(a: str, b: str):
    y, m = map(int, a.split("-"))
    out = []
    while f"{y}-{m:02d}" <= b:
        out.append(f"{y}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def fuente_del_mes(inv, mes: str):
    c = una_por_fecha([i for i in inv[C1] if i["properties"]["datetime"].startswith(mes)])
    if c:
        return C1, c
    v = una_por_fecha([i for i in inv[VIEJA] if i["properties"]["datetime"].startswith(mes)])
    return (VIEJA, v) if v else (None, [])


def leer_bandas(item, col: str, malla: Malla, bandas=("red", "green", "nir", "swir16", "swir22", "scl"), hilos=6):
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(hilos) as ex:
        partes = list(ex.map(lambda b: leer_banda(item, col, malla, b), bandas))
    return dict(zip(bandas, partes))


def leer_banda(item, col: str, malla: Malla, b: str):
    for _ in (0,):
        a = item["assets"][b]
        rb = (a.get("raster:bands") or [{}])[0]
        # Bandas de 10 m: se lee la primera vista reducida del COG (20 m), la mitad de bytes que decimar desde 10 m.
        nativa10 = (rb.get("spatial_resolution") or a.get("gsd") or 20) <= 10
        with rasterio.open(a["href"], **({"overview_level": 0} if nativa10 else {})) as ds:
            assert str(ds.crs) == CRS, (item["id"], ds.crs)
            assert abs(ds.res[0] - RES) < 1e-6, (item["id"], b, ds.res)
            win = from_bounds(malla.X0, malla.Y0, malla.X1, malla.Y1, ds.transform)
            rs = Resampling.nearest if b == "scl" else Resampling.average
            # La caja del municipio cae entera dentro de T14QKJ: sin boundless, GDAL usa las vistas reducidas del COG.
            dentro = win.col_off >= 0 and win.row_off >= 0 and win.col_off + win.width <= ds.width and win.row_off + win.height <= ds.height
            arr = ds.read(1, window=win, out_shape=(malla.H, malla.W), resampling=rs, boundless=not dentro, fill_value=0).astype("float32")
        if b == "scl":
            return arr.astype("uint8")
        esc = rb.get("scale", 0.0001)
        off = rb.get("offset", 0.0) if col == C1 else 0.0  # vieja: sin desplazamiento
        v = arr * esc + off
        v[arr == 0] = np.nan
        return v


def trae_mil_sin_restar(rojo, mascara) -> bool:
    v = rojo[mascara & np.isfinite(rojo) & (rojo > 0)]
    if v.size == 0:
        return False
    v = np.sort(v)
    return bool(v[int(v.size * 0.001)] > 0.1)


def indices_escena(d, malla: Malla):
    ok = ~np.isin(d["scl"], MALAS) & malla.mun
    with np.errstate(all="ignore"):
        nd = lambda a, b: (a - b) / (a + b)
        r = {"ndvi": nd(d["nir"], d["red"]), "ndbi": nd(d["swir16"], d["nir"]),
             "mndwi": nd(d["green"], d["swir16"]), "ndti": nd(d["swir16"], d["swir22"])}
    fin = ok.copy()
    for k in r:
        fin &= np.isfinite(r[k])
    for k in r:
        r[k] = np.where(fin, r[k], np.nan).astype("float32")
    r["ok"] = fin
    return r


def guardar_compuesto(f: Path, comp: dict, meta: dict):
    enc = {k: np.where(np.isfinite(comp[k]), np.clip(np.round(comp[k] * ESCALA), -32767, 32767), NODATA).astype("int16") for k in INDICES}
    enc["n"] = comp["n"].astype("uint8")
    np.savez_compressed(f, **enc, meta=np.array(json.dumps(meta)))


def leer_compuesto(mes: str):
    f = CACHE / "compuestos" / f"{mes}.npz"
    if not f.exists():
        return None
    z = np.load(f)
    out = {k: np.where(z[k] == NODATA, np.nan, z[k] / ESCALA).astype("float32") for k in INDICES}
    out["n"] = z["n"]
    out["ok"] = out["n"] > 0
    out["meta"] = json.loads(str(z["meta"]))
    return out
