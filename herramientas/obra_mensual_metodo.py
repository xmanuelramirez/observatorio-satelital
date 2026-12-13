"""
Mapa mensual de obra: reglas del método 1.1 con los ajustes del dictamen del juez del 12/12/2026 sobre la v1.1
(condiciones 16, 17, 21 y 22). Lee los compuestos del caché (obra_mensual_compuestos.py y obra_mensual_radar.py).

Cada regla cita su sección. Nada de lo que produce sale del equipo ni entra a git.
"""
from __future__ import annotations

import json
import os
import sys
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import obra_mensual_comun as om  # noqa: E402

warnings.filterwarnings("ignore", category=RuntimeWarning)

MESES = om.meses("2017-01", "2026-11")
IDX = {m: k for k, m in enumerate(MESES)}
T = len(MESES)
UMBRAL_NDBI = 0.08     # 3.1, regla de obra nueva vigente
NDVI_FINAL = 0.30      # 3.1
VERDE = 0.35           # 3.2: mes verde
CONFIRMA = 0.25        # 3.4
VENTANA_BASE = 6       # 3.1: tres meses válidos dentro de los seis previos
TOPE = 2               # 3.3: ±2 meses alrededor de la mediana del sitio
FECHADO = 3            # condición 16: intervalo de 3 meses o menos


def anio(t):
    return int(MESES[t][:4])


def mes_num(t):
    return int(MESES[t][5:7])


def anio_ventana(t):
    """3.4: el primer año en que el 1 de agosto cae dos meses o más después del mes de inicio."""
    return anio(t) if mes_num(t) <= 6 else anio(t) + 1


def t_de(mes):
    return IDX.get(mes)


# ---------------------------------------------------------------- fuentes (condiciones 1, 2 y 21)

def fuentes(empalme: dict, prueba_0400: bool):
    """Por mes: (grupo, archivo). Grupo 'normal' (c1 o vieja con empalme aprobado) o '04.00' (solo dentro de sí misma,
    condición 21). None si el mes no tiene fuente utilizable."""
    carpeta = om.CACHE / "compuestos"
    out = {}
    for mes in MESES:
        f = carpeta / f"{mes}.npz"
        if f.exists():
            out[mes] = ("normal", f, "c1")
            continue
        viejas = sorted(carpeta.glob(f"{mes}__*.npz"))
        pasan = [p for p in viejas if empalme.get(p.stem.split("__")[1], {}).get("veredicto") == "pasa"]
        if pasan:
            p = max(pasan, key=lambda p: p.stem.split("__")[1])
            out[mes] = ("normal", p, p.stem.split("__")[1])
        elif prueba_0400 and mes >= "2022-02" and (carpeta / f"{mes}__04.00.npz").exists():
            out[mes] = ("04.00", carpeta / f"{mes}__04.00.npz", "04.00")
        else:
            out[mes] = None
    return out


@dataclass
class Datos:
    malla: om.Malla
    celdas: np.ndarray            # índices planos de las celdas del municipio
    ndvi: np.ndarray              # int16 [T, N] x 10000, NODATA sin observación
    ndbi: np.ndarray
    mndwi: np.ndarray
    ndti: np.ndarray
    grupo: list                   # por mes: 'normal', '04.00' o None
    origen: list
    vv: np.ndarray | None = None  # int16 [T, N] dB x 100
    urb: np.ndarray = field(default=None)


def cargar(empalme: dict, prueba_0400: bool, con_radar=True) -> Datos:
    M = om.Malla()
    celdas = np.flatnonzero(M.mun.ravel())
    N = celdas.size
    arr = {k: np.full((T, N), om.NODATA, "int16") for k in om.INDICES}
    F = fuentes(empalme, prueba_0400)
    grupo, origen = [], []
    for t, mes in enumerate(MESES):
        if F[mes] is None:
            grupo.append(None); origen.append(None); continue
        z = np.load(F[mes][1])
        for k in om.INDICES:
            arr[k][t] = z[k].ravel()[celdas]
        grupo.append(F[mes][0]); origen.append(F[mes][2])
    vv = None
    if con_radar:
        vv = np.full((T, N), om.NODATA, "int16")
        for t, mes in enumerate(MESES):
            f = om.CACHE / "radar" / f"{mes}.npz"
            if f.exists():
                vv[t] = np.load(f)["vv_db100"].ravel()[celdas]
    return Datos(M, celdas, arr["ndvi"], arr["ndbi"], arr["mndwi"], arr["ndti"], grupo, origen, vv, M.urb.ravel()[celdas])


def f32(a):
    return np.where(a == om.NODATA, np.nan, a / om.ESCALA).astype("float32")


# ---------------------------------------------------------------- candidatos e inicio de la celda (3.1, 3.2, 17)

def candidatos(D: Datos, N_ndti: float | None):
    """3.1: candidato en t contra la mediana del NDBI de sus tres meses válidos dentro de los seis previos, del mismo
    grupo de fuente. Condición 17: con NDTI, ningún candidato con NDTI de N o más."""
    Nc = D.celdas.size
    cand = np.zeros((T, Nc), bool)
    for t in range(T):
        g = D.grupo[t]
        if g is None:
            continue
        vals = np.full((3, Nc), np.nan, "float32")
        cnt = np.zeros(Nc, "int8")
        for j in range(1, VENTANA_BASE + 1):
            s = t - j
            if s < 0:
                break
            if D.grupo[s] != g:      # 'normal' con 'normal'; '04.00' solo con '04.00'
                continue
            v = D.ndbi[s] != om.NODATA
            put = v & (cnt < 3)
            if not put.any():
                continue
            x = D.ndbi[s] / om.ESCALA
            for c in range(3):
                sel = put & (cnt == c)
                vals[c, sel] = x[sel]
            cnt[put] += 1
        base = np.median(vals, axis=0)
        ok = (cnt == 3) & (D.ndbi[t] != om.NODATA) & (D.ndvi[t] != om.NODATA) & (D.mndwi[t] != om.NODATA)
        m = ok & ((D.ndbi[t] / om.ESCALA - base) >= UMBRAL_NDBI) & (D.ndvi[t] / om.ESCALA <= NDVI_FINAL) & (D.mndwi[t] < 0)
        if N_ndti is not None:
            m &= ~((D.ndti[t] != om.NODATA) & (D.ndti[t] / om.ESCALA >= N_ndti))
        cand[t] = m
    return cand


def verdes(D: Datos):
    return (D.ndvi != om.NODATA) & (D.ndvi > int(VERDE * om.ESCALA))


def inicios(D: Datos, cand: np.ndarray, verde: np.ndarray):
    """3.2: el inicio es el primer mes candidato posterior al último mes verde antes de su ventana de confirmación.
    Un candidato seguido de un mes verde antes de su ventana no inicia. Tras un inicio, la celda solo vuelve a iniciar
    después de un mes verde. Devuelve una lista de (t, índices de celda)."""
    Nc = D.celdas.size
    BIG = np.int16(32000)
    sig = np.full(Nc, BIG, "int16")
    prox = np.empty((T, Nc), "int16")
    for t in range(T - 1, -1, -1):
        prox[t] = sig
        sig = np.where(verde[t], np.int16(t), sig)
    ult_ini = np.full(Nc, -1, "int16")
    ult_verde = np.full(Nc, -1, "int16")
    eventos = []
    for t in range(T):
        tw = t_de(f"{anio_ventana(t)}-08")
        tw = T if tw is None else tw
        eleg = cand[t] & (prox[t] >= tw)
        nuevo = eleg & ((ult_ini < 0) | (ult_verde > ult_ini))
        if nuevo.any():
            eventos.append((t, np.flatnonzero(nuevo)))
            ult_ini[nuevo] = t
        ult_verde[verde[t]] = t
    return eventos


# ---------------------------------------------------------------- sitios (3.3)

@dataclass
class Sitio:
    id: int
    celdas: np.ndarray       # índices compactos
    inicio: int              # t, mediana de las celdas
    rango: tuple
    anio_ventana: int
    estado: str = ""
    cobertura: float = 0.0
    ndvi_ventana: float | None = None
    segundas_lluvias: bool = False
    intervalo: tuple = (None, None)
    extra: dict = field(default_factory=dict)

    @property
    def ha(self):
        return self.celdas.size * om.HA


def sitios(D: Datos, eventos):
    """3.3: por año de ventana, celdas con inicio conexas por 8 vecinas; las que caen a más de dos meses de la mediana
    del grupo salen y se agrupan entre ellas en la vuelta siguiente (hasta 10); menos de 1 ha se descarta."""
    M = D.malla
    H, W = M.H, M.W
    por_anio = {}
    for t, cs in eventos:
        por_anio.setdefault(anio_ventana(t), []).append((t, cs))
    out = []
    plano = np.full(H * W, -1, "int64")
    plano[D.celdas] = np.arange(D.celdas.size)
    for yw in sorted(por_anio):
        ini = np.full(H * W, -1, "int16")
        for t, cs in por_anio[yw]:
            ini[D.celdas[cs]] = t
        ini = ini.reshape(H, W)
        libre = ini >= 0
        for _ in range(10):
            if not libre.any():
                break
            lab, n = ndimage.label(libre, structure=np.ones((3, 3)))
            sale = np.zeros((H, W), bool)
            for z, sl in enumerate(ndimage.find_objects(lab), start=1):
                if sl is None:
                    continue
                sub = lab[sl] == z
                if sub.sum() < om.MINCEL:
                    continue
                med = int(np.round(np.median(ini[sl][sub])))
                cerca = sub & (np.abs(ini[sl].astype(int) - med) <= TOPE)
                l2, n2 = ndimage.label(cerca, structure=np.ones((3, 3)))
                for z2 in range(1, n2 + 1):
                    s2 = l2 == z2
                    if s2.sum() >= om.MINCEL:
                        rr, cc = np.nonzero(s2)
                        flat = (rr + sl[0].start) * W + (cc + sl[1].start)
                        cm = plano[flat]
                        v = ini[sl][s2]
                        out.append(Sitio(len(out) + 1, cm, int(np.round(np.median(v))), (int(v.min()), int(v.max())), yw))
                sale[sl] |= sub & ~cerca
            libre = sale
    return out


# ---------------------------------------------------------------- confirmación (3.4)

_VENT = {}


def ndvi_ventana(D: Datos, yw: int, empalme: dict, prueba_0400: bool):
    """Mediana por celda del NDVI de todas las escenas limpias de agosto y septiembre del año, de fuente utilizable."""
    if yw in _VENT:
        return _VENT[yw]
    g = om.CACHE / "ndvi-agosep"
    pila = []
    for f in sorted(g.glob(f"{yw}-0[89]-*.npz")):
        lb = f.stem.split("__")[1]
        if lb != "c1":
            ok = empalme.get(lb, {}).get("veredicto") == "pasa" or (lb == "04.00" and prueba_0400)
            if not ok:
                continue
        # una escena por fecha: si hay c1, la vieja de esa fecha no entra
        fecha = f.stem.split("__")[0]
        if lb != "c1" and (g / f"{fecha}__c1.npz").exists():
            continue
        pila.append(np.load(f)["ndvi"].ravel()[D.celdas])
    if not pila:
        _VENT[yw] = None
        return None
    st = np.where(np.stack(pila) == om.NODATA, np.nan, np.stack(pila) / om.ESCALA)
    _VENT[yw] = np.nanmedian(st, axis=0).astype("float32")
    return _VENT[yw]


def confirmar(D: Datos, S: list, empalme: dict, prueba_0400: bool, ultimo_anio=2026):
    for s in S:
        yw = s.anio_ventana
        if yw > ultimo_anio:
            s.estado = "por confirmar"; continue
        v = ndvi_ventana(D, yw, empalme, prueba_0400)
        if v is None and yw + 1 <= ultimo_anio:
            v = ndvi_ventana(D, yw + 1, empalme, prueba_0400)
            s.segundas_lluvias = v is not None
        if v is None:
            s.estado = "por confirmar"; continue
        x = v[s.celdas]
        s.cobertura = float(np.isfinite(x).mean())
        if s.cobertura < 0.5:
            s.estado = "por confirmar"; continue
        s.ndvi_ventana = float(np.nanmedian(x))
        s.estado = "confirmado" if s.ndvi_ventana <= CONFIRMA else "reverdece"
    return S


# ---------------------------------------------------------------- serie del sitio, intervalo del inicio (condición 16)

def serie_sitio(D: Datos, s: Sitio, cual: str):
    a = getattr(D, cual)[:, s.celdas]
    x = np.where(a == om.NODATA, np.nan, a / (100.0 if cual == "vv" else om.ESCALA))
    obs = np.isfinite(x).mean(axis=1)
    med = np.nanmedian(x, axis=1)
    med[obs < 0.5] = np.nan      # mes observado: la mitad del sitio o más
    return med


def intervalo(D: Datos, s: Sitio):
    """Condición 16: del último mes verde (NDVI del sitio mayor de 0.35) antes del inicio al primer mes, desde el inicio,
    cuyo NDBI supera en 0.08 o más al del mismo mes del año anterior; sin tal mes, hasta el inicio de la ventana."""
    nd = serie_sitio(D, s, "ndvi")
    nb = serie_sitio(D, s, "ndbi")
    a = None
    for t in range(s.inicio, -1, -1):
        if np.isfinite(nd[t]) and nd[t] > VERDE:
            a = t; break
    tw = t_de(f"{s.anio_ventana}-08")
    tw = T if tw is None else tw
    b = tw
    for t in range(s.inicio, min(tw, T)):
        if t >= 12 and np.isfinite(nb[t]) and np.isfinite(nb[t - 12]) and nb[t] - nb[t - 12] >= UMBRAL_NDBI:
            b = t; break
    s.intervalo = (a, b)
    s.extra["ancho"] = (b - a) if a is not None else None
    s.extra["fechado"] = a is not None and (b - a) <= FECHADO
    return s


# ---------------------------------------------------------------- radar (3.6) y fin (3.7)

def delta_vv(D: Datos, s: Sitio, cand: np.ndarray, _ref={}):
    """3.6 (5a): mediana de VV de los mismos tres meses del calendario un año después menos la de los tres meses
    anteriores al inicio, menos el mismo cambio mediano de las celdas urbanas sin candidato en esos 15 meses."""
    t0 = s.inicio
    antes = [t0 - 3, t0 - 2, t0 - 1]
    despues = [t + 12 for t in antes]
    if antes[0] < 0 or despues[-1] >= T:
        return None
    vv = D.vv

    def med(cols, meses):
        a = vv[np.ix_(meses, cols)].astype("float32")
        a[a == om.NODATA] = np.nan
        return np.nanmedian(a / 100.0, axis=0)

    sitio = np.nanmedian(med(s.celdas, despues) - med(s.celdas, antes))
    if t0 not in _ref:
        libres = D.urb & ~cand[t0 - 3:t0 + 12].any(axis=0)
        cols = np.flatnonzero(libres)
        rng = np.random.default_rng(20261212)
        if cols.size > 200000:
            cols = np.sort(rng.choice(cols, 200000, replace=False))
        _ref[t0] = float(np.nanmedian(med(cols, despues) - med(cols, antes)))
    return float(sitio - _ref[t0])


def fin(D: Datos, s: Sitio, sig_ndbi: float, sig_vv: float):
    """3.7: activo mientras la mediana del sitio de NDBI o de VV cambia más de 2 sigma en algún mes de una ventana de
    tres. Fin: el último mes activo antes de tres meses observados seguidos sin cambio (un mes sin observación no cuenta
    como sin cambio, condición 21), o el mes en que el NDVI pasa de 0.35. None si sigue activo al final de los datos."""
    nb = serie_sitio(D, s, "ndbi")
    nd = serie_sitio(D, s, "ndvi")
    vv = serie_sitio(D, s, "vv") if D.vv is not None else np.full(T, np.nan)

    def cambios(x, sig):
        d = np.full(T, np.nan)
        prev = None
        for t in range(T):
            if np.isfinite(x[t]):
                if prev is not None:
                    d[t] = abs(x[t] - x[prev]) > 2 * sig
                prev = t
        return d

    cb, cv = cambios(nb, sig_ndbi), cambios(vv, sig_vv)
    ultimo_activo = s.inicio
    quietos = 0
    for t in range(s.inicio + 1, T):
        if np.isfinite(nd[t]) and nd[t] > VERDE:
            return t
        hubo = (cb[t] == 1) or (cv[t] == 1)
        observado = np.isfinite(cb[t])
        if hubo:
            ultimo_activo = t; quietos = 0
        elif observado:
            quietos += 1
            if quietos >= 3:
                return ultimo_activo
    return None
