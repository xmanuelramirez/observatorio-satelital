"""
Compuestos mensuales de Sentinel-1 RTC (Planetary Computer) para el mapa mensual de obra (método 1.1, 2.3 y 3.6).

Órbita fijada en el paso 0: la que cubre el municipio completo con más fechas (114 descendente: 298 escenas de 2016 a
2026 contra 291 de la 151; la 78 cubre cuatro décimos). VV en potencia lineal leída a 20 m sobre la malla común; por
mes, la mediana por celda, guardada en dB x 100. Por escena se guarda también la mediana de VV en la zona consolidada
(valor 2017 del uso de suelo anual dentro del límite urbano), para la prueba S1A contra S1D (condición 5c).

Uso: python herramientas/obra_mensual_radar.py AAAA-MM AAAA-MM
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import obra_mensual_comun as om  # noqa: E402

ORBITA = 114
CARPETA = om.CACHE / "radar"
_token = {"t": None, "vence": 0}


def token():
    if time.time() > _token["vence"]:
        r = json.load(urllib.request.urlopen("https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-rtc", timeout=60))
        _token["t"] = r["token"]
        _token["vence"] = time.time() + 30 * 60
    return _token["t"]


def leer_vv(esc, malla):
    href = esc["vv"] + "?" + token()
    dst = np.full((malla.H, malla.W), np.nan, "float32")
    with rasterio.open(href) as ds:
        # vista reducida más cercana a 20 m
        nivel = None
        for k, f in enumerate(ds.overviews(1)):
            if abs(ds.res[0] * f - om.RES) < 1e-6:
                nivel = k
    with rasterio.open(href, **({"overview_level": nivel} if nivel is not None else {})) as ds:
        src = ds.read(1).astype("float32") if str(ds.crs) != om.CRS else None
        if src is not None:
            src[src <= 0] = np.nan
            reproject(src, dst, src_transform=ds.transform, src_crs=ds.crs, dst_transform=malla.tr, dst_crs=om.CRS,
                      resampling=Resampling.average, src_nodata=np.nan, dst_nodata=np.nan)
        else:
            from rasterio.windows import from_bounds
            win = from_bounds(malla.X0, malla.Y0, malla.X1, malla.Y1, ds.transform)
            a = ds.read(1, window=win, out_shape=(malla.H, malla.W), resampling=Resampling.average, boundless=True, fill_value=0).astype("float32")
            a[a <= 0] = np.nan
            dst = a
    dst[~malla.mun] = np.nan
    return dst


def main():
    a, b = sys.argv[1], sys.argv[2]
    malla = om.Malla()
    u = malla.urbanizado()
    consolidada = (u == 2017) & malla.urb
    inv = json.load(open(CARPETA / "inventario.json"))
    inv = [e for e in inv if e["orbita"] == ORBITA and e["cobertura_municipio"] >= 0.98]
    stats_f = CARPETA / "escenas.json"
    stats = json.load(open(stats_f)) if stats_f.exists() else {}
    for mes in om.meses(a, b):
        f = CARPETA / f"{mes}.npz"
        if f.exists():
            continue
        lista = sorted({e["id"]: e for e in inv if e["fecha"].startswith(mes)}.values(), key=lambda e: e["fecha"])
        if not lista:
            print(mes, "sin escenas de la órbita", ORBITA, flush=True)
            continue
        t = time.time()

        def una(e):
            for intento in range(4):
                try:
                    return e, leer_vv(e, malla)
                except Exception as ex:
                    if intento == 3:
                        return e, repr(ex)
                    _token["vence"] = 0
                    time.sleep(10 * (intento + 1))

        pila = []
        with ThreadPoolExecutor(4) as ex:
            for e, v in ex.map(una, lista):
                if isinstance(v, str):
                    stats[e["id"]] = {"fecha": e["fecha"], "falla": v}
                    continue
                pila.append(v)
                c = v[consolidada]
                c = c[np.isfinite(c)]
                stats[e["id"]] = {"fecha": e["fecha"], "nombre": e["nombre"], "plataforma": e["plataforma"],
                                  "vv_consolidada_db": float(10 * np.log10(np.median(c))) if c.size else None}
        if not pila:
            continue
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            med = np.nanmedian(np.stack(pila), axis=0)
        db = np.where(np.isfinite(med) & (med > 0), np.clip(np.round(1000 * np.log10(np.where(med > 0, med, 1))), -32767, 32767), om.NODATA).astype("int16")
        np.savez_compressed(f, vv_db100=db, n=np.isfinite(np.stack(pila)).sum(axis=0).astype("uint8"),
                            meta=np.array(json.dumps({"mes": mes, "orbita": ORBITA, "escenas": [e["id"] for e in lista]})))
        json.dump(stats, open(stats_f, "w"), indent=0)
        print(mes, len(pila), "escenas", f"{time.time()-t:.0f} s", flush=True)


if __name__ == "__main__":
    main()
