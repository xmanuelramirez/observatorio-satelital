"""Paso 0 del radar (método 1.1, 2.3): escenas Sentinel-1 RTC de Planetary Computer sobre el municipio, 2016-2026,
por año, órbita y plataforma, y qué parte del municipio cubre cada escena."""
import json, sys, os, urllib.request, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import obra_mensual_comun as om  # noqa: E402
from shapely.geometry import shape
from shapely.ops import unary_union
m = om.Malla()
mun = unary_union([shape(f["geometry"]) for f in m.geo_mun["features"]])
URL = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
its = []
for y in range(2016, 2027):
    body = {"collections": ["sentinel-1-rtc"], "intersects": json.loads(json.dumps(mun.envelope.__geo_interface__)), "datetime": f"{y}-01-01T00:00:00Z/{y}-12-31T23:59:59Z", "limit": 250}
    url = URL
    while True:
        r = json.load(urllib.request.urlopen(urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}), timeout=180))
        its += r["features"]
        nx = [l for l in r.get("links", []) if l["rel"] == "next"]
        if not nx:
            break
        n = nx[0]
        if n.get("method", "GET") == "POST":
            body = {**body, **n["body"]} if n.get("merge") else n["body"]
        else:
            url = n["href"]; body = None
            r = json.load(urllib.request.urlopen(url, timeout=180)); its += r["features"]
            break
out = []
for f in its:
    p = f["properties"]
    cub = shape(f["geometry"]).intersection(mun).area / mun.area
    out.append({"id": f["id"], "fecha": p["datetime"][:10], "plataforma": p.get("platform") or f["id"][:3], "nombre": f["id"][:3],
                "orbita": p.get("sat:relative_orbit"), "sentido": p.get("sat:orbit_state"), "epsg": p.get("proj:epsg") or p.get("proj:code"),
                "cobertura_municipio": round(cub, 4), "vv": f["assets"]["vv"]["href"]})
json.dump(out, open(om.CACHE / "radar" / "inventario.json", "w"), indent=0)
c = collections.Counter((o["fecha"][:4], o["orbita"], o["nombre"]) for o in out if o["cobertura_municipio"] >= 0.98)
for k in sorted(c): print(k, c[k])
print("escenas", len(out), "con 98 % o más del municipio", sum(1 for o in out if o["cobertura_municipio"] >= 0.98))
cc = collections.Counter((o["orbita"], round(o["cobertura_municipio"], 1)) for o in out)
print(sorted(cc.items()))
