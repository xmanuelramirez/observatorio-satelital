"""
Condición 2 (empalme en NDBI) del dictamen del juez del 12/12/2026, en la forma de la v1.1 (2.2).

Por línea base de la colección vieja: fechas en que las dos colecciones traen la misma escena T14QKJ con menos de 10 %
de nube. En cada fecha, mediana de |NDBI vieja - NDBI c1| celda a celda, por separado en construido estable (valor 2017
del uso de suelo anual) y suelo no construido (valor 1), solo celdas limpias en las dos SCL. Pasa si hay 10 fechas o más
y la mediana de las medianas es de 0.02 o menos en las dos clases. Se lee la caja del límite urbano.
"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import obra_mensual_comun as om  # noqa: E402

def main():
    M = om.Malla(); f, c = M.recorte_urbano(); S = M.submalla(f, c)
    u = M.urbanizado()[f, c]
    inv = om.inventario(M)
    c1 = {}
    for i in om.una_por_fecha(inv[om.C1]):
        c1[i["properties"]["datetime"][:10]] = i
    res = {}
    for bl in ("00.01", "02.11", "03.01", "04.00"):
        viejas = {}
        for i in inv[om.VIEJA]:
            p = i["properties"]
            if p.get("s2:processing_baseline") == bl and om.legible(i):
                viejas.setdefault(p["datetime"][:10], i)
        fechas = sorted(d for d, i in viejas.items() if i["properties"]["eo:cloud_cover"] < 10 and d in c1 and c1[d]["properties"]["eo:cloud_cover"] < 10)
        r = {"fechas_posibles": fechas, "por_fecha": []}
        if len(fechas) < 10:
            r["veredicto"] = "sin contraste posible (menos de 10 fechas)"
            res[bl] = r; print(bl, r["veredicto"], len(fechas), flush=True); continue
        for d in fechas:
            bandas = ("red", "nir", "swir16", "scl")
            V = om.leer_bandas(viejas[d], om.VIEJA, S, bandas); C = om.leer_bandas(c1[d], om.C1, S, bandas)
            if om.trae_mil_sin_restar(V["red"], S.mun):
                r["por_fecha"].append({"fecha": d, "fuera": "trae el +1000 sin restar"}); continue
            okv = ~np.isin(V["scl"], om.MALAS); okc = ~np.isin(C["scl"], om.MALAS)
            with np.errstate(all="ignore"):
                nv = (V["swir16"] - V["nir"]) / (V["swir16"] + V["nir"]); nc = (C["swir16"] - C["nir"]) / (C["swir16"] + C["nir"])
            ok = okv & okc & np.isfinite(nv) & np.isfinite(nc) & S.mun
            fila = {"fecha": d, "limpio_urbano_vieja": round(float((okv & S.urb).sum() / S.urb.sum()), 4),
                    "limpio_urbano_c1": round(float((okc & S.urb).sum() / S.urb.sum()), 4)}
            for nombre, cl in (("construido_estable", u == 2017), ("no_construido", u == 1)):
                dlt = np.abs(nv - nc)[ok & cl]
                fila[nombre] = {"celdas": int(dlt.size), "mediana_abs": round(float(np.median(dlt)), 4) if dlt.size else None,
                                "mediana_con_signo": round(float(np.median((nv - nc)[ok & cl])), 4) if dlt.size else None}
            r["por_fecha"].append(fila); print(bl, fila, flush=True)
        val = [x for x in r["por_fecha"] if "fuera" not in x]
        if len(val) < 10:
            r["veredicto"] = f"sin contraste posible ({len(val)} fechas utilizables)"
        else:
            mb = float(np.median([x["construido_estable"]["mediana_abs"] for x in val]))
            mn = float(np.median([x["no_construido"]["mediana_abs"] for x in val]))
            r.update({"mediana_construido": round(mb, 4), "mediana_no_construido": round(mn, 4),
                      "veredicto": "pasa" if mb <= 0.02 and mn <= 0.02 else "no pasa"})
        res[bl] = r; print(bl, r["veredicto"], flush=True)
    json.dump(res, open(om.CACHE / "empalme.json", "w"), indent=1, ensure_ascii=False)

if __name__ == "__main__":
    main()
