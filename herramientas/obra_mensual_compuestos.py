"""
Compuestos mensuales de Sentinel-2 para el mapa mensual de obra (método 1.1, sección 2.4).

Por celda, la mediana de cada índice (NDVI, NDBI, MNDWI, NDTI) sobre las observaciones limpias del mes; el índice se
calcula por escena y después se toma la mediana. En los meses de la colección vieja se guarda un compuesto por línea
base (`AAAA-MM__LB.npz`), porque el empalme (condición 2) decide después cuáles entran. Las escenas viejas que traen el
+1000 sin restar quedan fuera.

Uso: python herramientas/obra_mensual_compuestos.py AAAA-MM AAAA-MM [c1|vieja|todas]
"""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
import obra_mensual_comun as om  # noqa: E402


def escena(args):
    item, col, malla = args
    for intento in range(4):
        try:
            d = om.leer_bandas(item, col, malla)
            break
        except Exception as e:  # red: se reintenta
            if intento == 3:
                return item, None, repr(e)
            time.sleep(10 * (intento + 1))
    p = item["properties"]
    info = {"id": item["id"], "fecha": p["datetime"][:10], "linea_base": p.get("s2:processing_baseline"),
            "nube": p.get("eo:cloud_cover"), "plataforma": p.get("platform")}
    if col == om.VIEJA:
        info["trae_mil_sin_restar"] = om.trae_mil_sin_restar(d["red"], malla.mun)
        if info["trae_mil_sin_restar"]:
            return item, None, info
    r = om.indices_escena(d, malla)
    info["limpio_municipio"] = round(float(r["ok"][malla.mun].mean()), 4)
    info["limpio_urbano"] = round(float(r["ok"][malla.urb].mean()), 4)
    return item, r, info


def componer(lista, col, malla, archivo, extra):
    infos, pilas = [], {k: [] for k in om.INDICES}
    with ThreadPoolExecutor(10) as ex:
        for item, r, info in ex.map(escena, [(i, col, malla) for i in lista]):
            if r is None:
                infos.append(info if isinstance(info, dict) else {"id": item["id"], "falla": info})
                continue
            infos.append(info)
            for k in om.INDICES:
                pilas[k].append(r[k])
            if extra["mes"][5:7] in ("08", "09"):
                # Ventana de confirmación (3.4): la mediana va sobre las observaciones limpias de agosto y septiembre
                # juntos, así que el NDVI de cada escena de esos meses se guarda aparte.
                g = om.CACHE / "ndvi-agosep"
                g.mkdir(exist_ok=True)
                nd = np.where(np.isfinite(r["ndvi"]), np.round(r["ndvi"] * om.ESCALA), om.NODATA).astype("int16")
                np.savez_compressed(g / f"{info['fecha']}__{extra.get('linea_base', 'c1')}.npz", ndvi=nd)
    if not pilas["ndvi"]:
        meta = {**extra, "coleccion": col, "escenas": infos, "usadas": 0}
        json.dump(meta, open(str(archivo) + ".sin-escenas.json", "w"), ensure_ascii=False, indent=1)
        return meta
    comp = {}
    with np.errstate(all="ignore"):
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for k in om.INDICES:
                st = np.stack(pilas[k])
                comp[k] = np.nanmedian(st, axis=0)
                if k == "ndvi":
                    comp["n"] = np.isfinite(st).sum(axis=0)
    meta = {**extra, "coleccion": col, "escenas": infos, "usadas": len(pilas["ndvi"]),
            "cobertura_municipio": round(float((comp["n"] > 0)[malla.mun].mean()), 4),
            "cobertura_urbana": round(float((comp["n"] > 0)[malla.urb].mean()), 4)}
    om.guardar_compuesto(archivo, comp, meta)
    return meta


def main():
    a, b = sys.argv[1], sys.argv[2]
    cual = sys.argv[3] if len(sys.argv) > 3 else "todas"
    malla = om.Malla()
    inv = om.inventario(malla)
    carpeta = om.CACHE / "compuestos"
    carpeta.mkdir(exist_ok=True)
    for mes in om.meses(a, b):
        col, lista = om.fuente_del_mes(inv, mes)
        if col is None:
            print(mes, "sin observacion", flush=True)
            continue
        if (cual == "c1" and col != om.C1) or (cual == "vieja" and col != om.VIEJA):
            continue
        # Economía de datos: una escena con 90 % o más de nube en el mosaico casi no deja celdas limpias.
        lista = [i for i in lista if (i["properties"].get("eo:cloud_cover") or 0) < om.NUBE_MAX]
        if not lista:
            print(mes, col, "todas las escenas con nube de", om.NUBE_MAX, "% o más", flush=True)
            continue
        t = time.time()
        if col == om.C1:
            f = carpeta / f"{mes}.npz"
            if f.exists():
                continue
            m = componer(lista, col, malla, f, {"mes": mes})
            print(mes, col, m["usadas"], "escenas", m.get("cobertura_urbana"), f"{time.time()-t:.0f} s", flush=True)
        else:
            for bl in sorted({i["properties"].get("s2:processing_baseline") for i in lista}):
                f = carpeta / f"{mes}__{bl}.npz"
                if f.exists():
                    continue
                sub = [i for i in lista if i["properties"].get("s2:processing_baseline") == bl]
                m = componer(sub, col, malla, f, {"mes": mes, "linea_base": bl})
                print(mes, col, bl, m["usadas"], "escenas", m.get("cobertura_urbana"), f"{time.time()-t:.0f} s", flush=True)


if __name__ == "__main__":
    main()
