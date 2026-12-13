"""
Afinación del mapa mensual de obra (método 1.1, sección 5; dictamen del juez del 12/12/2026 sobre la v1.1).

Subcomandos, en orden:
  prueba0400   condición 21: prueba indirecta de cada mes de la línea base 04.00
  base         corrida sin NDTI: sitios, sigma, N del NDTI, muestra de 60 sitios para la revisión de la afinación
  laminas      tiras de color verdadero de la muestra, para la revisión (sin el mes del método)
  final        con la revisión hecha: decisión del NDTI, T del radar, S1A contra S1D, fin y bancos, intervalos,
               concentración (condición 18), condición 7 repetida (22), sorteo de los 24 meses, cobertura
Todo se escribe en el caché (fuera de OneDrive y de git) y en ORDENES-DEL-MASTER/2026-12-12-afinacion/.
"""
from __future__ import annotations

import json
import os
import pickle
import sys

import numpy as np
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import obra_mensual_comun as om  # noqa: E402
import obra_mensual_metodo as mt  # noqa: E402

SALIDA = om.RAIZ / "ORDENES-DEL-MASTER" / "2026-12-12-afinacion"
SALIDA.mkdir(parents=True, exist_ok=True)
SEMILLA = 20261212
PLAZA = (-101.6827, 21.1222)  # Plaza Principal de León (lon, lat), para ubicar la manzana del centro histórico


def guardar(nombre, obj):
    json.dump(obj, open(SALIDA / nombre, "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=float)


def leer_json(nombre, defecto=None):
    f = SALIDA / nombre
    return json.load(open(f, encoding="utf-8")) if f.exists() else defecto


def empalme():
    return json.load(open(om.CACHE / "empalme.json", encoding="utf-8"))


# ------------------------------------------------------------------------------------------- condición 21

def prueba0400():
    """Cada mes de 04.00: la mediana de NDVI y de NDBI sobre construido estable (valor 2017) cae dentro del rango del
    mismo mes de 2019 a 2025 en c1, ampliado 0.02."""
    M = om.Malla()
    est = M.urbanizado() == 2017
    res = {}
    todos = True
    for mes in om.meses("2022-01", "2022-12"):
        f = om.CACHE / "compuestos" / f"{mes}__04.00.npz"
        if not f.exists():
            continue
        z = np.load(f)
        val = {k: float(np.median(z[k][est & (z[k] != om.NODATA)]) / om.ESCALA) for k in ("ndvi", "ndbi")}
        rango = {k: [] for k in val}
        for y in range(2019, 2026):
            g = om.CACHE / "compuestos" / f"{y}-{mes[5:]}.npz"
            if g.exists():
                w = np.load(g)
                for k in val:
                    rango[k].append(float(np.median(w[k][est & (w[k] != om.NODATA)]) / om.ESCALA))
        fila = {"mes": mes}
        ok = True
        for k in val:
            lo, hi = min(rango[k]) - 0.02, max(rango[k]) + 0.02
            dentro = lo <= val[k] <= hi
            ok &= dentro
            fila[k] = {"04.00": round(val[k], 4), "rango_c1_2019_2025": [round(min(rango[k]), 4), round(max(rango[k]), 4)],
                       "anios_c1": len(rango[k]), "dentro": dentro}
        fila["pasa"] = ok
        todos &= ok
        res[mes] = fila
        print(json.dumps(fila, ensure_ascii=False), flush=True)
    res["veredicto"] = "pasa" if todos and res else "no pasa"
    guardar("prueba-0400.json", res)
    print("condición 21:", res["veredicto"])


def prueba_0400_pasa():
    r = leer_json("prueba-0400.json", {})
    return r.get("veredicto") == "pasa"


# ------------------------------------------------------------------------------------------- corrida

def correr(D, N_ndti):
    cand = mt.candidatos(D, N_ndti)
    verde = mt.verdes(D)
    ev = mt.inicios(D, cand, verde)
    S = mt.sitios(D, ev)
    mt.confirmar(D, S, empalme(), prueba_0400_pasa())
    return cand, verde, S


def cohorte(S, a, b, estado="confirmado", urbano=None, D=None):
    ta, tb = mt.t_de(a), mt.t_de(b)
    out = [s for s in S if ta <= s.inicio <= tb and (estado is None or s.estado == estado)]
    if urbano:
        out = [s for s in out if D.urb[s.celdas].mean() >= 0.5]
    return out


def por_mes(S, clave=lambda s: s.inicio):
    d = {}
    for s in S:
        k = mt.MESES[clave(s)] if clave(s) is not None and clave(s) < mt.T else "fuera de los datos"
        d[k] = d.get(k, 0.0) + s.ha
    return dict(sorted(d.items()))


def concentracion(S, clave=lambda s: s.inicio):
    """Condición 18: la mayor parte de la superficie confirmada que junta un par de meses seguidos."""
    tot = sum(s.ha for s in S)
    if tot == 0:
        return {"total_ha": 0}
    v = np.zeros(mt.T + 1)
    for s in S:
        k = clave(s)
        v[min(k, mt.T)] += s.ha
    pares = v[:-1] + np.r_[v[1:-1], 0]
    k = int(np.argmax(pares))
    return {"total_ha": round(tot, 1), "par_mayor": [mt.MESES[k], mt.MESES[k + 1] if k + 1 < mt.T else "fin"],
            "ha_par_mayor": round(float(pares[k]), 1), "proporcion": round(float(pares[k] / tot), 3),
            "pasa": bool(pares[k] / tot <= 0.5)}


# ------------------------------------------------------------------------------------------- sigma (3.7, condición 4)

def superficies_sigma(D, cand):
    M = D.malla
    u = M.urbanizado()
    t0, t1 = mt.t_de("2018-01"), mt.t_de("2023-12")
    # suelo desnudo estable: sin candidato en 2018-2023 y NDVI de 0.25 o menos en todos sus compuestos limpios
    obs = D.ndvi[t0:t1 + 1] != om.NODATA
    bajo = (~obs) | (D.ndvi[t0:t1 + 1] <= int(0.25 * om.ESCALA))
    desnudo = (~cand[t0:t1 + 1].any(axis=0)) & bajo.all(axis=0) & (obs.sum(axis=0) >= 24)
    # manzana del centro: la ventana de 5 x 5 celdas más cercana a la Plaza Principal con las 25 celdas construidas
    # desde 2017 en el uso de suelo anual y mediana de NDVI 2018-2023 de 0.20 o menos
    from rasterio.warp import transform
    xs, ys = transform("EPSG:4326", om.CRS, [PLAZA[0]], [PLAZA[1]])
    c0 = int((xs[0] - M.X0) // om.RES); r0 = int((M.Y1 - ys[0]) // om.RES)
    plano = np.full(M.H * M.W, -1, "int64"); plano[D.celdas] = np.arange(D.celdas.size)
    med_ndvi = np.nanmedian(mt.f32(D.ndvi[t0:t1 + 1]), axis=0)
    mejor = None
    for rad in range(0, 60):
        for dr in range(-rad, rad + 1):
            for dc in range(-rad, rad + 1):
                if max(abs(dr), abs(dc)) != rad:
                    continue
                r, c = r0 + dr - 2, c0 + dc - 2
                blk = u[r:r + 5, c:c + 5]
                if blk.shape == (5, 5) and (blk == 2017).all():
                    idx = plano[(np.arange(r, r + 5)[:, None] * M.W + np.arange(c, c + 5)[None, :]).ravel()]
                    if (idx >= 0).all() and np.nanmedian(med_ndvi[idx]) <= 0.20:
                        mejor = (r, c, idx); break
            if mejor:
                break
        if mejor:
            break
    r, c, idx = mejor
    x0 = M.X0 + c * om.RES; y1 = M.Y1 - r * om.RES
    centro = np.zeros(D.celdas.size, bool); centro[idx] = True
    poligono = [[x0, y1], [x0 + 100, y1], [x0 + 100, y1 - 100], [x0, y1 - 100], [x0, y1]]
    return desnudo, centro, poligono


def sigma_de(D, mask, cual):
    t0, t1 = mt.t_de("2018-01"), mt.t_de("2023-12")
    a = getattr(D, cual)[t0:t1 + 1][:, mask].astype("float32")
    a[a == om.NODATA] = np.nan
    x = np.nanmedian(a / (100.0 if cual == "vv" else om.ESCALA), axis=1)
    x = x[np.isfinite(x)]
    return float(np.std(np.diff(x), ddof=1)), int(x.size)


# ------------------------------------------------------------------------------------------- base

def base():
    D = mt.cargar(empalme(), prueba_0400_pasa())
    cand, verde, S = correr(D, None)
    desnudo, centro, poligono = superficies_sigma(D, cand)
    sig = {}
    for cual in ("ndbi", "vv"):
        sc, nc = sigma_de(D, centro, cual)
        sd, nd = sigma_de(D, desnudo, cual)
        sig[cual] = {"centro": round(sc, 4), "meses_centro": nc, "suelo_desnudo": round(sd, 4), "meses_desnudo": nd,
                     "usado": round(max(sc, sd), 4)}
    sig["celdas_suelo_desnudo"] = int(desnudo.sum()); sig["ha_suelo_desnudo"] = round(float(desnudo.sum() * om.HA), 1)
    sig["manzana_centro_32614"] = poligono
    print("sigma", sig, flush=True)
    # N del NDTI (condición 17): percentil 90 del NDTI del sitio en su mes de inicio, sitios confirmados con inicio
    # de julio y agosto de 2024
    cal = cohorte(S, "2024-07", "2024-08")
    ndti_ini = [float(mt.serie_sitio(D, s, "ndti")[s.inicio]) for s in cal]
    ndti_ini = [x for x in ndti_ini if np.isfinite(x)]
    N = float(np.percentile(ndti_ini, 90)) if ndti_ini else None
    print("N del NDTI", N, "con", len(ndti_ini), "sitios", flush=True)
    # muestra de la afinación: 30 inicios de octubre a mayo y 30 de junio a septiembre, sitios confirmados de
    # ene-2024 a jun-2025, semilla fija
    afi = cohorte(S, "2024-01", "2025-06")
    rng = np.random.default_rng(SEMILLA)
    est = [s for s in afi if mt.mes_num(s.inicio) in (10, 11, 12, 1, 2, 3, 4, 5)]
    llu = [s for s in afi if mt.mes_num(s.inicio) in (6, 7, 8, 9)]
    m1 = [est[i] for i in rng.permutation(len(est))[:30]]
    m2 = [llu[i] for i in rng.permutation(len(llu))[:30]]
    muestra = [{"clave": f"A{k+1:02d}", "sitio": s.id} for k, s in enumerate(sorted(m1 + m2, key=lambda s: rng.random()))]
    guardar("base.json", {"sigma": sig, "N_ndti": N, "sitios_calibracion_ndti": len(ndti_ini),
                          "muestra_revision": muestra, "estiaje_disponibles": len(est), "lluvias_disponibles": len(llu)})
    pickle.dump({"S": S}, open(om.CACHE / "base-sitios.pkl", "wb"))
    print("sitios", len(S), "confirmados", sum(s.estado == "confirmado" for s in S), flush=True)


# ------------------------------------------------------------------------------------------- láminas para la revisión

def laminas():
    """Tira de 12 meses en color verdadero de Sentinel-2 (10 m) por sitio de la muestra, sin el mes del método: la
    ventana empieza entre 8 y 4 meses antes del inicio, con desfase sorteado, para que la posición no lo delate."""
    import rasterio
    from rasterio.windows import from_bounds
    from PIL import Image, ImageDraw
    from collections import defaultdict
    b = leer_json("base.json")
    S = {s.id: s for s in pickle.load(open(om.CACHE / "base-sitios.pkl", "rb"))["S"]}
    M = om.Malla()
    inv = om.inventario(M)
    rng = np.random.default_rng(SEMILLA + 1)
    carpeta = SALIDA / "laminas"; carpeta.mkdir(exist_ok=True)
    plano_r, plano_c = np.divmod(np.flatnonzero(M.mun.ravel()), M.W)
    pedidos = defaultdict(list)   # escena -> [(clave, k, caja)]
    fichas = {}
    for e in b["muestra_revision"]:
        s = S[e["sitio"]]
        rr, cc = plano_r[s.celdas], plano_c[s.celdas]
        x0 = M.X0 + cc.min() * om.RES - 200; x1 = M.X0 + (cc.max() + 1) * om.RES + 200
        y1 = M.Y1 - rr.min() * om.RES + 200; y0 = M.Y1 - (rr.max() + 1) * om.RES - 200
        lado = max(x1 - x0, y1 - y0, 600)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        caja = (cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2)
        t0 = s.inicio - int(rng.integers(4, 9))
        meses = [mt.MESES[t] for t in range(t0, t0 + 12) if 0 <= t < mt.T]
        fichas[e["clave"]] = {"caja": caja, "meses": meses, "rr": rr, "cc": cc}
        for k, mes in enumerate(meses):
            cands = [i for i in om.una_por_fecha([i for i in inv[om.C1] if i["properties"]["datetime"].startswith(mes)])]
            if cands:
                it = min(cands, key=lambda i: i["properties"]["eo:cloud_cover"])
                pedidos[it["id"]].append((e["clave"], k, caja, it))
    imgs = defaultdict(dict)
    recortes = om.CACHE / "laminas-recortes"; recortes.mkdir(exist_ok=True)
    for sid, lst in sorted(pedidos.items()):
        f = recortes / f"{sid}.npz"
        if f.exists():   # reanudable: los recortes de cada escena se guardan al leerla
            z = np.load(f)
            for clave, k, caja, it in lst:
                imgs[clave][k] = (z[f"{clave}_{k}"], it["properties"]["datetime"][:10])
            continue
        href = lst[0][3]["assets"]["visual"]["href"]
        guardar_ = {}
        with rasterio.open(href) as ds:
            for clave, k, caja, it in lst:
                win = from_bounds(*caja, ds.transform)
                a = ds.read(window=win, out_shape=(3, 120, 120), boundless=True, fill_value=0)
                imgs[clave][k] = (np.moveaxis(a, 0, -1), it["properties"]["datetime"][:10])
                guardar_[f"{clave}_{k}"] = imgs[clave][k][0]
        np.savez(f, **guardar_)
        print("escena", sid, len(lst), flush=True)
    for clave, f in fichas.items():
        lam = Image.new("RGB", (6 * 130, 2 * 145), "white")
        d = ImageDraw.Draw(lam)
        x0, y0, x1, y1 = f["caja"]
        # contorno del sitio: celdas del borde
        for k, mes in enumerate(f["meses"]):
            ox, oy = (k % 6) * 130 + 5, (k // 6) * 145 + 20
            if k in imgs[clave]:
                arr, fecha = imgs[clave][k]
                im = Image.fromarray(np.clip(arr.astype(float) * 1.6, 0, 255).astype("uint8"))
                lam.paste(im, (ox, oy))
                d.text((ox, oy - 16), f"{k+1:02d}  {mes}", fill="black")
            else:
                d.text((ox, oy - 16), f"{k+1:02d}  {mes}  sin imagen", fill="black")
            px = (M.X0 + f["cc"] * om.RES + om.RES / 2 - x0) / (x1 - x0) * 120 + ox
            py = (y1 - (M.Y1 - f["rr"] * om.RES - om.RES / 2)) / (y1 - y0) * 120 + oy
            for xx, yy in zip(px[::3], py[::3]):
                d.point((xx, yy), fill=(255, 0, 255))
        lam.save(carpeta / f"{clave}.png")
    guardar("laminas.json", {c: f["meses"] for c, f in fichas.items()})


# ------------------------------------------------------------------------------------------- radar: T (5b) y S1D (5c)

def calibrar_T(D, desnudo):
    """5b: positivos, manchas de 1 ha o más que pasan a construido en el uso de suelo anual en el año Y (2019 a 2023; 2018 pediría oct-dic de 2016, fuera de la malla de la serie);
    negativos, bloques de 1 ha en suelo desnudo estable y en parcelas agrícolas (valor 1 y mediana de NDVI de ago-sep de
    2018 a 2023 mayor de 0.35), con años sorteados. Cambio: VV de oct-dic de Y+1 menos oct-dic de Y-2, menos el mismo
    cambio mediano de la zona consolidada. T por el índice de Youden."""
    M = D.malla
    u = M.urbanizado()
    plano = np.full(M.H * M.W, -1, "int64"); plano[D.celdas] = np.arange(D.celdas.size)
    cons = np.flatnonzero((u.ravel()[D.celdas] == 2017) & D.urb)
    rng = np.random.default_rng(SEMILLA)

    def vvmed(cols, meses):
        a = D.vv[np.ix_(meses, cols)].astype("float32"); a[a == om.NODATA] = np.nan
        return np.nanmedian(a / 100.0, axis=0)

    def meses_od(y):
        return [mt.t_de(f"{y}-{m}") for m in ("10", "11", "12")]

    ref = {}
    for Y in range(2019, 2024):
        ref[Y] = float(np.nanmedian(vvmed(cons, meses_od(Y + 1)) - vvmed(cons, meses_od(Y - 2))))
    pos = []
    for Y in range(2019, 2024):
        lab, n = ndimage.label(u == Y, structure=np.ones((3, 3)))
        for z, sl in enumerate(ndimage.find_objects(lab), start=1):
            sub = lab[sl] == z
            if sub.sum() < om.MINCEL:
                continue
            rr, cc = np.nonzero(sub)
            cols = plano[(rr + sl[0].start) * M.W + (cc + sl[1].start)]
            cols = cols[cols >= 0]
            if cols.size < om.MINCEL:
                continue
            pos.append((Y, float(np.nanmedian(vvmed(cols, meses_od(Y + 1)) - vvmed(cols, meses_od(Y - 2))) - ref[Y])))
    t0, t1 = mt.t_de("2018-01"), mt.t_de("2023-12")
    agos = [t for t in range(t0, t1 + 1) if mt.mes_num(t) in (8, 9)]
    a = D.ndvi[agos].astype("float32"); a[a == om.NODATA] = np.nan
    agri = (u.ravel()[D.celdas] == 1) & (np.nanmedian(a / om.ESCALA, axis=0) > 0.35)
    negs = []
    for nombre, mask in (("suelo desnudo estable", desnudo), ("agrícola", agri)):
        g = np.zeros(M.H * M.W, bool); g[D.celdas[mask]] = True; g = g.reshape(M.H, M.W)
        H5, W5 = M.H // 5, M.W // 5
        blk = g[:H5 * 5, :W5 * 5].reshape(H5, 5, W5, 5).all(axis=(1, 3))
        br, bc = np.nonzero(blk)
        k = rng.permutation(br.size)[: max(1, len(pos) // 2)]
        for i in k:
            Y = int(rng.integers(2019, 2024))
            rr = np.repeat(np.arange(br[i] * 5, br[i] * 5 + 5), 5); cc = np.tile(np.arange(bc[i] * 5, bc[i] * 5 + 5), 5)
            cols = plano[rr * M.W + cc]
            negs.append((nombre, Y, float(np.nanmedian(vvmed(cols, meses_od(Y + 1)) - vvmed(cols, meses_od(Y - 2))) - ref[Y])))
    p = np.array([x for _, x in pos if np.isfinite(x)]); q = np.array([x for _, _, x in negs if np.isfinite(x)])
    mejor = (None, -1)
    for th in np.unique(np.r_[p, q]):
        J = (p >= th).mean() - (q >= th).mean()
        if J > mejor[1]:
            mejor = (float(th), float(J))
    return {"positivos": int(p.size), "negativos": int(q.size), "mediana_positivos_db": round(float(np.median(p)), 3),
            "mediana_negativos_db": round(float(np.median(q)), 3), "T_db": round(mejor[0], 3), "youden_J": round(mejor[1], 3),
            "sensibilidad": round(float((p >= mejor[0]).mean()), 3), "falsos_positivos": round(float((q >= mejor[0]).mean()), 3),
            "positivos_por_anio": {Y: sum(1 for y, _ in pos if y == Y) for Y in range(2019, 2024)},
            "nivel": "señal de estructura" if np.median(p) > np.median(q) else "con señal de radar",
            "referencia_consolidada_db": {Y: round(v, 3) for Y, v in ref.items()}}


def s1a_s1d():
    """5c: pares S1A y S1D a seis días o menos en 2025-2026, órbita fijada; mediana de VV en la zona consolidada."""
    from datetime import date
    st = json.load(open(om.CACHE / "radar" / "escenas.json"))
    A = [(date.fromisoformat(v["fecha"]), v["vv_consolidada_db"]) for v in st.values() if v.get("nombre") == "S1A" and v["fecha"] >= "2025-01" and v.get("vv_consolidada_db") is not None]
    Dd = [(date.fromisoformat(v["fecha"]), v["vv_consolidada_db"]) for v in st.values() if v.get("nombre") == "S1D" and v.get("vv_consolidada_db") is not None]
    pares = []
    for fd, vd in Dd:
        cerca = [(abs((fd - fa).days), fa, va) for fa, va in A if abs((fd - fa).days) <= 6]
        if cerca:
            dd, fa, va = min(cerca)
            pares.append({"s1d": str(fd), "s1a": str(fa), "dias": dd, "diferencia_db": round(vd - va, 3)})
    med = float(np.median([p["diferencia_db"] for p in pares])) if pares else None
    return {"pares": pares, "mediana_db": None if med is None else round(med, 3),
            "veredicto": None if med is None else ("S1D entra" if abs(med) <= 0.5 else "S1D fuera"),
            "fechas_s1d": len(Dd)}


# ------------------------------------------------------------------------------------------- condición 7 repetida

def condicion7(D, S):
    """Zonas de la regla vieja como el juez (T13QHD, pares de una fecha) y superficie confirmada por el método con el
    código congelado dentro de ellas. Las escenas T13QHD se releen si el caché de la primera prueba ya no está."""
    import importlib.util
    import rasterio
    from rasterio.warp import reproject
    from rasterio.enums import Resampling
    c7 = om.RAIZ / "ORDENES-DEL-MASTER" / "2026-12-12-condicion-7"
    items = json.load(open(c7 / "items.json"))
    spec = importlib.util.spec_from_file_location("c7lib", os.path.abspath(__file__).replace("obra_mensual_afinacion.py", "obra_mensual_c7lib.py"))
    lib = importlib.util.module_from_spec(spec); spec.loader.exec_module(lib)
    M = D.malla
    conf = np.zeros(M.H * M.W, bool)
    for s in S:
        if s.estado == "confirmado" and mt.t_de("2025-07") <= s.inicio <= mt.t_de("2026-06"):
            conf[D.celdas[s.celdas]] = True
    conf = conf.reshape(M.H, M.W) & M.urb
    out = []
    for a, b, juez in lib.VENT:
        lab = lib.zonas_viejas(items, a, b)
        dst = np.zeros((M.H, M.W), "int32")
        reproject(lab.astype("int32"), dst, src_transform=lib.M13.tr, src_crs=lib.M13.crs, dst_transform=M.tr, dst_crs=om.CRS, resampling=Resampling.nearest)
        zm = dst > 0
        ha13 = float((lab > 0).sum() * om.HA); cb = float((conf & zm).sum() * om.HA)
        lim = 0.10 * ha13
        out.append({"ventana": f"{a} a {b}", "marcadas_ha": round(ha13, 1), "juez_ha": juez, "metodo_confirma_ha": round(cb, 1),
                    "de_cada_100": round(100 * cb / ha13, 2), "tope_10_ha": round(lim, 1), "pasa": cb <= lim})
    return out


# ------------------------------------------------------------------------------------------- final

def final():
    b = leer_json("base.json")
    rev = leer_json("revision-afinacion.json")
    assert rev, "falta la revisión de la muestra (revision-afinacion.json)"
    emp = empalme(); p0400 = prueba_0400_pasa()
    D = mt.cargar(emp, p0400)
    S0 = pickle.load(open(om.CACHE / "base-sitios.pkl", "rb"))["S"]
    S0d = {s.id: s for s in S0}
    res = {"sigma": b["sigma"], "N_ndti": b["N_ndti"]}
    # --- NDTI (3.5 con las condiciones 6 y 17)
    N = b["N_ndti"]
    if N is None:   # condición 17 sin sitios de calibración: el NDTI no entra y la corrida es la misma de base
        cand1, S1 = None, S0
    else:
        cand1, verde1, S1 = correr(D, N)
    conf1 = np.zeros(D.celdas.size, "int32")
    for s in S1:
        if s.estado == "confirmado":
            conf1[s.celdas] = s.id
    S1d = {s.id: s for s in S1}

    def con_ndti(s):
        ids, cnt = np.unique(conf1[s.celdas], return_counts=True)
        m = ids > 0
        if not m.any() or cnt[m].max() < 0.5 * s.celdas.size:
            return None
        return S1d[int(ids[m][np.argmax(cnt[m])])]

    filas = []
    for e in b["muestra_revision"]:
        s = S0d[e["sitio"]]; r = rev[e["clave"]]
        s1 = con_ndti(s)
        filas.append({"clave": e["clave"], "inicio_sin": mt.MESES[s.inicio], "inicio_con": mt.MESES[s1.inicio] if s1 else None,
                      "revisor": r.get("mes"), "revisor_obra": r.get("obra"), "estiaje": mt.mes_num(s.inicio) in (10, 11, 12, 1, 2, 3, 4, 5)})

    def precision(fs, clave):
        ok = [f for f in fs if f["revisor_obra"] == "si" and f["revisor"]]
        if not ok:
            return None, 0
        bien = sum(1 for f in ok if f[clave] and abs(mt.t_de(f[clave]) - mt.t_de(f["revisor"])) <= 1)
        return bien / len(ok), len(ok)

    est = [f for f in filas if f["estiaje"]]
    p_sin, n_e = precision(est, "inicio_sin"); p_con, _ = precision(est, "inicio_con")
    afi0 = cohorte(S0, "2024-01", "2025-06")
    perdidas = {}
    for nombre, meses_ in (("nov-may", (11, 12, 1, 2, 3, 4, 5)), ("jul-oct", (7, 8, 9, 10)), ("oct-may", (10, 11, 12, 1, 2, 3, 4, 5)), ("jun-sep", (6, 7, 8, 9))):
        grupo = [s for s in afi0 if mt.mes_num(s.inicio) in meses_]
        perd = [s for s in grupo if con_ndti(s) is None]
        perdidas[nombre] = {"sitios": len(grupo), "perdidos": len(perd), "de_cada_100": round(100 * len(perd) / len(grupo), 1) if grupo else None}
    entra = (p_sin is not None and p_con is not None and p_con - p_sin >= 0.10
             and all((perdidas[k]["de_cada_100"] or 0) <= 10 for k in ("nov-may", "jul-oct")))
    res["ndti"] = {"muestra": filas, "precision_estiaje_sin": p_sin, "precision_estiaje_con": p_con, "revisados_estiaje": n_e,
                   "precision_lluvias_sin": precision([f for f in filas if not f["estiaje"]], "inicio_sin")[0],
                   "precision_lluvias_con": precision([f for f in filas if not f["estiaje"]], "inicio_con")[0],
                   "perdidas": perdidas, "entra": bool(entra)}
    print("NDTI", res["ndti"]["precision_estiaje_sin"], res["ndti"]["precision_estiaje_con"], perdidas, entra, flush=True)
    if entra:
        cand, S = cand1, S1
    else:
        cand, S = mt.candidatos(D, None), S0
    # --- radar
    t0, t1 = mt.t_de("2018-01"), mt.t_de("2023-12")
    desnudo, centro, _ = superficies_sigma(D, cand)
    res["radar_T"] = calibrar_T(D, desnudo)
    res["s1a_s1d"] = s1a_s1d()
    print("T", res["radar_T"]["T_db"], res["radar_T"]["nivel"], "S1D", res["s1a_s1d"]["veredicto"], flush=True)
    T_db = res["radar_T"]["T_db"]
    sig_b, sig_v = b["sigma"]["ndbi"]["usado"], b["sigma"]["vv"]["usado"]
    # --- cohortes
    afi = cohorte(S, "2024-01", "2025-06")
    afi_u = [s for s in afi if D.urb[s.celdas].mean() >= 0.5]
    c7 = cohorte(S, "2025-07", "2026-06", urbano=True, D=D)
    for s in afi + c7:
        mt.intervalo(D, s)
        s.extra["dvv"] = mt.delta_vv(D, s, cand)
        s.extra["senal"] = s.extra["dvv"] is not None and s.extra["dvv"] >= T_db
    dur, banco = [], {}
    for s in afi:
        f = mt.fin(D, s, sig_b, sig_v)
        s.extra["fin"] = f
        d = (f - s.inicio + 1) if f is not None else None
        s.extra["duracion"] = d
        if d is not None:
            dur.append(d)
        if (d is None or d > 24) and not s.extra["senal"] and s.inicio + 24 < mt.T:
            y = mt.anio(s.inicio + 24); banco[y] = banco.get(y, 0.0) + s.ha
    res["fin"] = {"sitios_con_fin": len(dur), "sitios_sin_fin_en_los_datos": sum(1 for s in afi if s.extra["fin"] is None),
                  "duracion_mediana_meses": float(np.median(dur)) if dur else None,
                  "duracion_p90_meses": float(np.percentile(dur, 90)) if dur else None,
                  "contraste_3_a_24": bool(dur and 3 <= np.median(dur) <= 24), "ha_a_banco_por_anio": {k: round(v, 1) for k, v in banco.items()}}

    def resumen(C, nombre):
        fe = [s for s in C if s.extra.get("fechado")]
        return {"cohorte": nombre, "sitios": len(C), "ha": round(sum(s.ha for s in C), 1),
                "por_mes_de_inicio": {k: round(v, 1) for k, v in por_mes(C).items()},
                "concentracion_por_inicio": concentracion(C),
                "ha_inicio_fechado": round(sum(s.ha for s in fe), 1), "ha_inicio_incierto": round(sum(s.ha for s in C) - sum(s.ha for s in fe), 1),
                "concentracion_inicio_fechado": concentracion(fe),
                "ancho_mediano_intervalo": float(np.median([s.extra["ancho"] for s in C if s.extra["ancho"] is not None])) if C else None,
                "con_senal_radar_ha": round(sum(s.ha for s in C if s.extra.get("senal")), 1)}

    res["cohortes"] = [resumen(afi, "afinación, municipio (inicios ene-2024 a jun-2025)"),
                       resumen(afi_u, "afinación, límite urbano"), resumen(c7, "condición 7, límite urbano (inicios jul-2025 a jun-2026)")]
    res["condicion_18_pasa"] = all(c["concentracion_por_inicio"].get("pasa", False) for c in res["cohortes"])
    print(json.dumps(res["cohortes"], ensure_ascii=False)[:3000], flush=True)
    # --- segundas lluvias de la cohorte de afinación (informativo; el umbral es de la validación)
    sl = {}
    for s in afi:
        v = mt.ndvi_ventana(D, s.anio_ventana + 1, emp, p0400)
        if v is not None:
            x = v[s.celdas]; k = "nov-abr" if mt.mes_num(s.inicio) in (11, 12, 1, 2, 3, 4) else ("may-jun" if mt.mes_num(s.inicio) in (5, 6) else "jul-oct")
            a = sl.setdefault(k, [0.0, 0.0]); a[0] += s.ha; a[1] += float(np.mean(x > 0.35)) * s.ha
    res["segundas_lluvias_afinacion"] = {k: {"ha": round(a[0], 1), "reverdece_de_cada_100": round(100 * a[1] / a[0], 1)} for k, a in sl.items()}
    # --- condición 7 con el código congelado
    res["condicion_7"] = condicion7(D, S)
    print("cond 7", res["condicion_7"], flush=True)
    # --- sorteo de los 24 meses (6.1)
    elig = [m for m in om.meses("2018-01", "2023-12") if D.grupo[mt.t_de(m)] is not None]
    rng = np.random.default_rng(SEMILLA)
    nm = [m for m in elig if int(m[5:]) in (11, 12, 1, 2, 3, 4, 5)]
    jo = [m for m in elig if int(m[5:]) in (6, 7, 8, 9, 10)]
    p1 = [nm[i] for i in rng.permutation(len(nm))]; p2 = [jo[i] for i in rng.permutation(len(jo))]
    res["sorteo"] = {"nov_may": sorted(p1[:12]), "jun_oct": sorted(p2[:12]), "reemplazos_nov_may": p1[12:], "reemplazos_jun_oct": p2[12:],
                     "meses_elegibles": len(elig)}
    # --- fuentes y cobertura (paso 0)
    cob = {}
    for t, m in enumerate(mt.MESES):
        f = mt.fuentes(emp, p0400)[m]
        if f is None:
            cob[m] = None; continue
        meta = json.loads(str(np.load(f[1])["meta"]))
        cob[m] = {"grupo": f[0], "origen": f[2], "escenas": meta["usadas"], "cobertura_municipio": meta.get("cobertura_municipio"),
                  "cobertura_urbana": meta.get("cobertura_urbana")}
    res["fuentes_y_cobertura"] = cob
    res["meses_sin_detectar_inicios"] = [m for t, m in enumerate(mt.MESES) if D.grupo[t] is None]
    guardar("final.json", res)
    pickle.dump({"S": S, "entra_ndti": entra}, open(om.CACHE / "final-sitios.pkl", "wb"))


if __name__ == "__main__":
    {"prueba0400": prueba0400, "base": base, "laminas": laminas, "final": final}[sys.argv[1]]()
