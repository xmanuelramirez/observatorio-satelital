# Observatorio satelital, Planeacion Hidrica Leon

Lee bandas de Sentinel-2, Landsat y Sentinel-1 recortadas a los poligonos del
departamento, calcula indices, compara dos fechas, agrupa el territorio con
k-means y arma pares InSAR para subsidencia. Todo corre en el navegador,
contra catalogos abiertos y sin ninguna credencial.

Publicado en https://observatorio-satelital.sapal.workers.dev

Desde el 25/11/2026 la lleva el subagente `satellite` de SISPLAN. El estado, los compromisos con fecha y las trampas
conocidas al traspaso están en `TRASPASO-SESION-2026-11-25.md`.

```bash
npm install
npm run dev        # vite, puerto 5173
npm run tipos      # tsc; vite build no revisa tipos
npm run build      # tsc, vite y el podado de capas
npm run local      # build servido con las cabeceras reales, puerto 8787
npm run desplegar  # build y publicacion en Cloudflare
```

## Por que esta armada asi

| Pregunta | Respuesta |
|---|---|
| Quien la usa | Publico general. Sin autenticacion: todo lo que muestra puede ser publico, y lo que no, no entra al build |
| Trata datos personales | No. Ni captura, ni cuentas, ni coordenadas de tomas |
| El navegador escribe algo | No. Sin base de datos |
| Necesita calculo periodico | No. No hay precomputo: cada calculo depende de la escena y el area que se elijan en el momento |

### Clasificacion de los datos

| Conjunto | Nivel | Tratamiento |
|---|---|---|
| Limite municipal, limite urbano, cuenca Palote | Publico | Se publican en `capas/` |
| Estaciones EMA | Publicable | Su ubicacion dejo de ser reservada (Carlos, 24 y 25/09/2026). Aqui sigue sin publicarse porque no aporta al analisis de escenas, no porque este prohibida |
| Sensores en arroyos | Reservado | Ubicacion de instrumentacion. Fuera del repositorio (`.gitignore`), fuera del bundle y podadas de `dist/` |
| Escenas Sentinel-2, Landsat, Sentinel-1 | Publico | No se guardan: se leen al vuelo del catalogo |
| Resultados de HyP3 en `public/insar/` | Interno | Fuera del repositorio (`.gitignore`); solo se ven en local |

### Calculo en el navegador

La regla del departamento es que el calculo pesado no corra en el navegador.
Aqui es una excepcion consciente: el calculo depende de escena, fecha, area,
indice y rejilla elegidos al momento, y precalcular todas las combinaciones no
es viable. Lo pesado se acota leyendo solo la ventana del area por rangos HTTP,
con rejillas de 256 a 1024 celdas, y guardando en memoria las bandas ya
leidas. InSAR, que si es calculo de horas, corre fuera, en HyP3.

Lo que si se calcula aqui corre en un Web Worker (`src/trabajador/calculo.worker.ts`),
no en el hilo de la interfaz. El worker lee las bandas, calcula y pinta los
pixeles; a la pagina solo le llega un arreglo RGBA transferido, que se vuelve
PNG y se pone como `ImageOverlay`. Antes el pintado con georaster congelaba la
pagina hasta 1.4 s por calculo; ahora ninguna tarea del hilo principal pasa de
50 ms. georaster queda solo para el color verdadero de la escena y el TIF de
InSAR.

En `npm run dev` el worker fallaba con "buffer error" al descomprimir: Vite
descubria geotiff y pako a media sesion y el worker terminaba con copias
distintas. `optimizeDeps.include` en `vite.config.ts` los empaqueta desde el
arranque. El build nunca tuvo el problema.

## De donde salen los datos

| Coleccion | Catalogo | Resolucion | Revisita |
|---|---|---|---|
| Sentinel-2 L2A | Earth Search (AWS Open Data) | 10 m | 5 dias nominal |
| Landsat 8/9 C2 L2 | Microsoft Planetary Computer | 30 m | 16 dias por satelite |
| Sentinel-1 RTC | Microsoft Planetary Computer | 10 m | 6 dias con 1C y 1D |

Los dos catalogos se eligieron por lo que dejan leer desde una pagina web.
Earth Search publica Sentinel-2 como COG abiertos, sin firma ni token. Sus
assets de Landsat y Sentinel-1, en cambio, son URIs `s3://` de cubetas
requester-pays: el navegador no puede tocarlos. Planetary Computer guarda esos
mismos COG en blobs privados pero entrega un SAS anonimo y gratuito con una
llamada a su firmador, asi que sirve para las dos misiones que faltaban.

Google Earth Engine quedo descartado a proposito. Su nivel gratuito excluye de
forma explicita los entregables de tipo fee-for-service, y el uso operativo de
gobierno exige licencia comercial de pago.

## Como funciona el analisis

1. Se busca en el catalogo STAC por poligono, rango de fechas y nubosidad. La
   busqueda pagina: con una sola pagina, un periodo de dos anios devolvia solo
   lo mas reciente y la fecha vieja contra la que comparar nunca aparecia.
2. La rejilla de analisis se define desde el area, en grados, y no desde la
   escena. Es la pieza que sostiene todo lo demas: la misma celda significa el
   mismo lugar en cualquier escena y cualquier fecha.
3. Al elegir una o varias escenas, se leen sus bandas por rangos HTTP, ya
   recortadas al area y remuestreadas a esa rejilla. Asi B11 a 20 m y B04 a
   10 m quedan alineadas pixel a pixel sin trabajo manual.
4. La escala y el desplazamiento de cada banda salen del propio item STAC, no
   de constantes escritas a mano. Importa: el offset no se cancela en una
   diferencia normalizada, y sin aplicarlo el NDVI sale mal.
5. Cada escena se recorta a su propia huella y las escenas del dia se funden en
   un mosaico: gana la primera que tenga validas todas sus bandas en la celda.
6. La rejilla se recorta al poligono real por barrido de lineas, no al
   rectangulo envolvente.
7. Sobre eso se calcula el indice o se corre k-means.

El recorte se valido contra el dato oficial: sobre `LIMITE.geojson` la mascara
da 1,281.2 km2 y el `Shape_Area` del shapefile dice 1,282.19 km2, una
diferencia de 0.08 por ciento estable entre las rejillas de 256 y 2048.

### Por que la rejilla esta en grados

Leon queda pegado al meridiano 102, que es el borde entre las zonas UTM 13 y
14. Sus dos mallas de Sentinel-2 caen cada una de un lado: 13QHD publica en
EPSG:32613 y 14QKJ en EPSG:32614. No hay rejilla nativa comun entre ellas.

Eso no era solo un estorbo para mosaicar. Antes, cada escena imponia su propia
rejilla en su propio CRS, asi que comparar dos fechas cuyas escenas venian de
mallas distintas restaba celdas que no eran el mismo lugar. La rejilla comun
en 4326 elimina el problema de raiz.

Se paga con la escala: un grado de longitud mide distinto que uno de latitud, y
ambos cambian con la latitud. Las hectareas usan la serie elipsoidal WGS84
evaluada en el centro del area, no el atajo esferico, que dejaba la superficie
del municipio 0.2 por ciento corta.

### Mosaico del dia

Cada escena de la lista se puede activar o desactivar; el boton del dia une
todas sus mallas de una vez. La leyenda reporta que porcentaje del area aporto
cada escena y cuanto quedo sin dato. La seleccion siempre es de un solo dia.

### Indices

NDVI, NDWI, MNDWI, NDBI y NBR. La rampa se estira entre los percentiles 2 y 98
de los pixeles validos del area, no entre -1 y 1, para que el contraste sirva.

### Mascara de nubes por pixel

El filtro de nubosidad de la busqueda es por escena completa: una escena con
15 por ciento de nubes pasa aunque esas nubes caigan justo sobre Leon. La
mascara por pixel usa la banda que publica cada mision, SCL en Sentinel-2 y
QA_PIXEL en Landsat, y descarta nube, sombra, cirro y nieve antes de calcular
nada. Sentinel-1 es radar y no la necesita.

Los tres estados se distinguen a proposito: despejado, nube y sin dato. Una
escena de Landsat que solo cubre un tercio del municipio deja el resto sin
dato, y contarlo como nube reportaba 99 por ciento de nubosidad en una escena
que declaraba 59. La nota dice el porcentaje nublado de lo que cada escena
alcanza a ver, y cuanto del area cubre.

Que cambia en la practica, sobre el mismo par del limite urbano
(26/08/2024 contra 05/09/2026): sin mascara salen 102 zonas de obra y 266.9
ha; con mascara, 91 zonas y 238.9 ha. Once zonas eran nube de la fecha base,
que a 1.2 por ciento de nubosidad declarada ya bastaba para inventarlas.

Como efecto util, el mosaico del dia rinde mas: donde una malla queda
nublada, la otra aporta.

### Obra nueva

Detecta desarrollos entre dos fechas. No basta con que suba el NDBI: un
terreno que se seco entre las dos tomas lo sube igual, y en un municipio con
media superficie agricola eso llenaria el mapa de falsos positivos. Se piden
tres condiciones a la vez: el NDBI sube al menos el umbral, el NDVI final
queda por debajo de 0.30, y el MNDWI final es negativo para descartar agua.

Las celdas que cumplen se agrupan en zonas conexas por vecindad de 8 y se
descartan las menores al area minima, porque celdas sueltas no son un
desarrollo. Cada zona se reporta con su superficie y su centro en grados, y se
marca en el mapa con un circulo cuyo radio va con la raiz del area.

El resultado son candidatos, no un dictamen: un despalme sin construir cumple
la misma regla y a 10 m una casa sola no se distingue. La app avisa cuando las
dos fechas caen en temporadas distintas, porque comparar seca contra lluvias
infla el cambio; para obra nueva conviene el mismo mes de dos anios.

Corrida de ejemplo sobre el limite urbano, 26/08/2024 contra 05/09/2026:
102 zonas, 266.9 ha, la mayor de 11.0 ha.

### Separacion temporal

Al comparar dos fechas, el panel muestra cuantos dias las separan y cada
cuanto revisita la coleccion. Es lo primero que hay que saber para interpretar
un cambio: no es lo mismo un mes que dos anios.

### k-means

Bandas de entrada a eleccion, de 2 a 8 clases. Los valores se estandarizan
antes de agrupar para que una banda con rango mas amplio no domine. La siembra
es tipo k-means++ y el generador aleatorio lleva semilla fija, asi que la misma
escena con los mismos ajustes da exactamente las mismas clases. La leyenda
reporta hectareas y porcentaje por clase, y el centroide en reflectancia.

### Calor

Temperatura de superficie con la banda termica de Landsat, que el item
declara en Kelvin con su escala. Es temperatura de la superficie, no del
aire: el asfalto a mediodia pasa de 50 grados mientras el termometro marca
30, asi que sirve para comparar zonas entre si.

Corrida sobre el limite urbano el 26/08/2026: media 39.7 grados, entre 32.9
y 44.9.

### Agua y crecida con radar

Sentinel-1 no ve color, ve rugosidad: el agua en calma devuelve poca senal y
sale oscura. Con un umbral sobre VV se dibuja la lamina; con fecha base se
separa agua permanente, agua nueva y agua que desaparecio.

Solo compara celdas con dato en las dos fechas. Cada pasada cubre una franja
distinta, y sin ese cuidado una toma incompleta reportaba como "agua que
desaparecio" lo que era falta de imagen.

### Serie de tiempo

Media de un indice sobre el area, fecha por fecha, con las fechas repartidas
a lo largo del periodo. Corre sobre rejilla de 128 porque la media de miles
de hectareas no cambia por afinar la celda. Se puede cancelar y copiar como
CSV.

Corrida sobre la cuenca Palote, 12 fechas de dos anios: NDVI de 0.64 en
septiembre a 0.21 en enero.

### Calidad de agua

NDCI para clorofila, con el borde rojo B05, y NDTI para turbidez relativa.
Los dos fuerzan el recorte a la lamina de agua: sobre tierra un NDCI alto es
vegetacion, no clorofila. La lamina se dibuja con MNDWI y no con NDWI porque
el concreto tambien tiene NDWI alto.

## Organizacion de la interfaz

El mapa ocupa toda la pantalla. En el margen izquierdo flota una columna de
tarjetas independientes: titulo y area de interes, y luego Escenas, Serie de
tiempo, Capas de referencia, Hidrologia y Capas del mapa. Funcionan como
acordeon: abrir una pliega la que estaba abierta, y cada tarjeta plegada dice
en una linea que tiene o que se eligio. Escenas es un flujo de tres pasos
numerados (busqueda, escena y analisis) que se pliegan al cumplirse.

"Ver en pantalla completa" abre las escenas encontradas en una galeria con la
vista previa grande, por fecha, para elegir cual analizar. La vista previa es
la del catalogo (343 px en Sentinel-2): sirve para ver nubes, no para medir.

A la derecha flotan la escena en el mapa (arriba) y la simbologia con las
notas del calculo plegadas (abajo).

## Sacar resultados de la plataforma

Hasta el 28 de septiembre de 2026 lo calculado vivia solo en la pantalla y habia que copiarlo a
mano. Ahora hay dos salidas, y las dos dan lo mismo:

**En la app.** La tarjeta de simbologia trae dos botones, CSV y JSON, que descargan el resultado
que esta en el mapa con sus clases, sus cifras y las notas del calculo. Se genera en el propio
navegador; no hay servidor de por medio.

**Desde la linea de comandos**, para medir muchos poligonos de una vez:

```bash
npm run medir -- --capa public/capas/LIMITE_URBANO.geojson --id HAS   --modo cobertura --version-marco urbano-v1
```

Modos: `cobertura`, `obra`, `calor` e `indice`. Escribe `salidas/medidas-*.csv` y `.json`, con
una fila por poligono. `salidas/` no se versiona.

Dos reglas que vienen de la revision tecnica independiente del 27/09/2026 y no se tocan:

1. **El identificador del poligono es el de la capa de origen.** La herramienta no inventa ni
   renombra identificadores; si la capa trae `id_subcuenca`, ese viaja a la tabla.
2. **Cada fila lleva `version_marco`**, que se declara al correr. Conviven dos divisiones de
   subcuencas en el departamento (66 en la app de CAUCE y 63 en la capa de numero de curva, con
   solo 19 identificadores en comun): sin saber con cual se calculo, la cifra no se puede cruzar
   con nada. La revision tecnica independiente cerro el punto el 28/09/2026: los identificadores
   de `NUMERO_DE_CURVA`
   salieron de un MDT Copernicus que CAUCE retiro, asi que **no se cruzan por `VALUE`, `id` ni
   numero de fila** con `subbasins.geojson` ni con ninguna otra capa de subcuencas. La unidad
   buena sera el marco v1 de CAUCE, y sobre ella se reagregara el numero de curva.

Las escenas se buscan **una vez para toda la capa**, no por poligono, para que todas las filas
queden medidas con la misma fecha. Buscar por poligono le daria a cada uno la escena que mejor
le venga y la tabla dejaria de ser comparable.

Prueba de que las cifras cierran: sobre `LIMITE_URBANO`, cuyos rasgos traen su superficie en la
propiedad `HAS`, el area medida por la herramienta reprodujo la declarada con diferencias
menores al 0.2 por ciento (22,756 ha declaradas contra 22,724 medidas en el poligono mayor).

### Suelo desnudo: dos hallazgos que cambian como se usa

El modo `desnudo` mide suelo sin vegetacion y sin edificar, con dos fechas de la misma
temporada. Autorizado el 28/09/2026 para los criterios de sitio de NBS (una obra de
infiltracion se colmata si su cuenca aporta sedimento). Umbral NDVI < 0.20, fijado antes de
medir, de Carlson y Ripley 1997 y Sobrino et al. 2004.

**1. El NDVI bajo no distingue suelo de pavimento.** La primera corrida dio 47 por ciento de
"suelo desnudo" en plena zona urbana: era la ciudad, no suelo. El asfalto y los techos tienen
tan poca vegetacion como un despalme. Se corrigio excluyendo la clase Construido de ESA
WorldCover, ademas del agua por MNDWI. Con eso la misma zona urbana dio 3.3 por ciento, que es
lo esperable.

**2. La temporada domina el resultado.** Los mismos cinco poligonos, mismo metodo, distinta
fecha:

| Poligono | Mayo (secas) | Septiembre (lluvias) |
|---|---|---|
| Zona urbana principal | 19.0 % (4,307 ha) | 3.3 % (720 ha) |
| Poligono de 43 ha | 70.7 % | 16.1 % |

Seis veces mas suelo desnudo en secas, sin que el terreno haya cambiado: es el ciclo agricola.
De ahi la regla que viaja en cada fila de la salida: **el criterio se evalua con dos fechas de
la misma temporada, y dos mediciones de temporadas distintas no se comparan.** Un barbecho y un
despalme son los dos suelo sin vegetacion y ninguna banda los separa; el uso se confirma aparte.

Como referencia, el mismo poligono urbano tiene 362 ha de suelo desnudo en WorldCover 2021
contra 720 ha medidas en septiembre de 2026: el producto global envejece, que es justo el motivo
de haber agregado esta medida.

## Resumen semanal

`.github/workflows/resumen-semanal.yml` corre cada lunes a medianoche de Leon
(`npm run semanal`, tambien a mano desde Actions). Compara la escena
Sentinel-2 limpia mas reciente de la zona urbana contra la mas cercana a un
mes antes, con los umbrales con que abre la app (NDBI +0.08, zonas de 1 ha o
mas, mascara de nubes), y sube a `semanal/` un JSON con las cifras y un PNG en
color verdadero con las cinco zonas mayores numeradas. El vigia de
`9. AGENTES` lo lee y lo manda por Telegram; el flujo no tiene mas permiso que
escribir en este repositorio.

## Dos catalogos, dos formas de preguntar

Earth Search sirve Sentinel-2 y se le pregunta por POST. A Planetary
Computer, que sirve Landsat y Sentinel-1, se le pregunta por GET: el 23 de
septiembre de 2026 su puerta de enlace empezo a contestar 405 al OPTIONS que
el navegador manda antes de un POST con cuerpo JSON, y las dos colecciones se
quedaron sin catalogo con "Failed to fetch". El GET no necesita esa consulta
previa y devuelve lo mismo, con el mismo orden y el mismo filtro de nubes.
Si algun dia Microsoft lo arregla, esto puede volver a POST, pero no hay
motivo para hacerlo.

## Capas de referencia

Productos globales ya calculados que se recortan al area y se miden. No son
escenas: no hay fecha que elegir ni nubosidad que filtrar.

| Producto | Fuente | Resolucion |
|---|---|---|
| Agua historica | JRC Global Surface Water | 30 m, 1984 a 2021 |
| Cobertura del suelo | ESA WorldCover v200 | 10 m, 2021 |
| Evapotranspiracion anual | MODIS MYD16A3GF v061 (Aqua) | 500 m, anual |

La etiqueta de la ultima decia MOD16A3GF, de Terra, y la capa era de Aqua. La
coleccion `modis-16A3GF-061` trae los dos satelites, un item por anio y tesela,
y el codigo leia todos los del anio y los mosaicaba en el orden en que
respondia el catalogo: Aqua primero, Terra tapando sus huecos. Lo encontro una
revision tecnica independiente el 29/09/2026. Desde el 30/09 el producto se fija por plataforma y la
etiqueta dice Aqua. **Las cifras no cambiaron** y las imagenes salieron
identicas byte a byte, lo que confirma que Terra no estaba aportando nada: la
capa siempre fue Aqua, mal rotulada.

MOD16 y MYD16 **no son productos termicos**: modelan la evapotranspiracion con
Penman-Monteith, no la derivan de la temperatura de superficie. Sirven de
contexto por subcuenca, municipio o acuifero; por sector o por macrocircuito
no, porque esas unidades son mas chicas que la celda de 500 m. El contrato pide
ET «con productos termicos de acceso abierto», asi que esta capa no cumple esa
linea y no la sustituye.

MODIS obligo a leer la proyeccion desde las geo keys del archivo: su rejilla
sinusoidal no tiene codigo EPSG, asi que declara 32767 y hay que armar la
proyeccion por partes. ECOSTRESS, que seria la opcion fina para
evapotranspiracion, no esta en Planetary Computer y necesitaria tuberia
aparte con cuenta de Earthdata.

Las tres se precalculan antes de desplegar, para las tres areas, y viajan en
`public/precalculado/<area>/<producto>.png` con su `.json` de leyenda y notas.
En el navegador solo se descarga la imagen: la cobertura del municipio pasa de
8.8 s de lectura y calculo a unos 0.1 s. Si falta el archivo, la app cae al
calculo en vivo. Los productos cambian cada ano o nunca, asi que se regeneran a
mano cuando sale una version nueva:

```bash
npm run precalcular
```

Tarda un par de minutos por las pausas entre peticiones (Planetary Computer
responde 429 si se le pide seguido).

## Escurrimiento

Metodo del numero de curva del SCS sobre las **68 unidades de la unidad B' del
marco v1 del departamento**, desde el 1 de octubre de 2026. Lo que aporta el
satelite no es el numero de curva, que ya existe, sino cuanta superficie se
impermeabilizo: las zonas del modo Obra se reparten por subcuenca y suben el
numero de curva en proporcion al area que ocupan.

**La lamina se multiplica por la superficie con numero de curva, no por el area
declarada de la subcuenca: 1,633.85 km2 con CN dentro de las 68 unidades de B',
de 1,634.15 km2 con CN en total, sobre 3,010.32 km2 que declaran las unidades.**
Las dos primeras responden preguntas distintas y conviene no mezclarlas: la
segunda es toda la superficie con numero de curva, y los 0.30 km2 de diferencia
quedan fuera de toda unidad de B'. El escurrimiento usa la primera, porque
calcula por unidad. Multiplicar por el area completa aplicaria un CN a terreno
que nunca se caracterizo, que es extrapolar y no medir.

Lo que limita esa extension **es la capa de suelos, no el limite urbano**.
Medido el 01/10/2026 sobre las 68 unidades: la fraccion de cada una con numero
de curva y la fraccion dentro de la capa de suelos coinciden con diferencia
media de medio punto porcentual. No es un parecido, es la misma frontera.

Y esa capa de suelos esta a su vez recortada: su extension es la del area de
interes de **una division de subcuencas ya retirada**, no la de las 68 unidades
de ahora. Es decir que el limite de hoy no responde a ninguna razon del suelo
ni del terreno, sino a por donde pasaba una frontera anterior. **Se amplia en
el corte del 1 de noviembre de 2026**, y con eso cambiara la superficie con
numero de curva y, con ella, el volumen.

El CN **no usa uso de suelo**: la cobertura sale de Sentinel-2 y el suelo de
`EDAFOLOGIA_PH`, dentro y fuera del municipio. La franja exterior no tiene
validacion propia.

**Como se cita el CN de una unidad.** 30 de las 68 no tienen cobertura completa,
y el 01/10/2026 una revision tecnica independiente fijo una lista nominal para
ellas: las unidades 51 y 72 se citan con rotulo del porcentaje que cubre su CN;
106, 110, 114 y 125 con su banda de error, entre 3.7 y 6.7 puntos; y **las otras
24 no citan su CN como el de la unidad**, ni se rellenan con promedios ni con
vecinos. En la tabla esas filas dicen «CN no atribuible a la unidad» y siguen
calculando sobre la parte medida. Eso regula como se cita, no como se calcula.

Corrida de contraste, con 50 mm de lluvia, condicion media y las cinco zonas de
obra del reporte semanal del 22 de septiembre de 2026 (12.5 ha en la zona
urbana, insumo versionado en `semanal/obra-nueva-urbana.json`): **32.17 millones
de m3 sobre 1,633.85 km2, y de esos, 2,063.6 m3 los agrega la obra nueva.**

Sobre la capa anterior, 63 unidades de una particion trazada sobre un MDT ya
retirado, la misma corrida daba 31.89 millones de m3 sobre 1,619.35 km2 con
2,128.9 m3 de obra. Las dos diferencias tienen explicacion y ninguna es un
cambio de metodo:

- **El volumen base sube 0.9 por ciento por como se cuenta el borde**, no porque
  haya mas terreno medido: la superficie con CN se cuenta en celdas enteras de
  100 m, y ese borde suma. Medido sobre la malla de 10 m, la superficie seria
  practicamente la misma que antes.
- **Lo que agrega la obra baja 3.1 por ciento por una sola de las cinco zonas.**
  Esa zona pasa de una subcuenca con CN 81.6 a otra con CN 92.5 y aporta 133.7
  m3 menos. Cuanto mas alto es el CN de partida, menos agrega una hectarea nueva
  impermeable, porque queda menos recorrido hasta el 98 de una superficie
  impermeable. La superficie de la subcuenca **no interviene**: se cancela en el
  calculo.

La corrida que estuvo publicada hasta el 28 de septiembre de 2026 (45.6 millones
de m3 sobre 2,290 km2, con 37,669 m3 de 239 ha entre 2024 y 2026) se retiro ese
dia. La primera cifra estaba inflada por dos defectos: 12 unidades que se caian
sin mensaje por venir como GeometryCollection y la lamina multiplicada por el
area completa. La segunda no se pudo rehacer porque aquellas zonas de obra no
quedaron guardadas como insumo; por eso la corrida de contraste sale ahora de un
archivo versionado.

La capa `NUMERO_DE_CURVA_MARCO_V1.geojson` es interna y no viaja al sitio publico; el
podado la excluye y el panel avisa cuando falta. **Tampoco se versiona, y su
descripcion viaja con ella**, no en este repositorio. La capa historica de 63
unidades se conserva fuera de esta app, con su propia marca de procedencia, y
sus identificadores **no** se cruzan con los de B'.

## Capas

Las cinco capas de `public/capas` vienen de
`3. PLANEACION INTEGRAL/extracted/public`, que es la copia en WGS84. La copia
de `extracted/shapefiles` esta en EPSG:32614 y no sirve ni para Leaflet ni para
STAC. Sirven como area de interes las tres de poligono: limite municipal,
limite urbano y cuenca Palote.

Las otras dos, estaciones EMA y sensores en arroyos, estan marcadas
`publica: false` en `src/datos/capas.ts`. No hacen falta para analizar una
escena y no salen en un build publico.

La ubicacion de las EMA dejo de ser reservada el 24 de septiembre de 2026, y el
25 Carlos confirmo que tampoco lo son las redes de infraestructura. Eso cambia
como se clasifica el dato, no lo que hace esta app: la capa de EMA sigue sin
publicarse porque no aporta al analisis de una escena. Publicarla son tres
pasos: sacarla del `.gitignore`, moverla al arreglo publico de `capas.ts` y
agregarla a la lista blanca de `podar-capas.mjs`.

El estado del SCADA y el contenido del PSH y PRH no entran a esta app en ninguna
forma. Del padron entran solo los totales anuales de tomas nuevas del panel
«Ritmo de crecimiento» (decision de Carlos del 19 de noviembre de 2026), en la
imagen precalculada tras Access y fuera del repositorio; ninguna cuenta,
coordenada ni dato por toma.

## Despliegue

Cloudflare Workers con assets estaticos y sin codigo, igual que Indicadores
Climaticos, en la cuenta personal de Carlos por decision del 17 de septiembre
de 2026 mientras no exista la institucional. No es Pages porque ese dia
Cloudflare rechazo crear cualquier proyecto Pages nuevo en la cuenta. Los
assets de Workers aplican `public/_headers` igual. El despliegue es a mano:

```bash
npm run desplegar
```

`.github/workflows/verificar.yml` revisa cada push: tipos, build publico, que
no haya capas internas en `dist/` y `npm audit` con umbral alto. No despliega
y no usa ninguna credencial.

**Regla R10 (01/12/2026, SEGURIDAD H-23): la puerta va antes del merge.** Antes
de que algo entre a `main` se corre `npm run puerta` (auditar con las
excepciones de `.audit-excepciones.json`, auditar del sitio sin excepciones y
`tsc -b --force`; el repositorio no tiene pruebas unitarias). Si todo da 0,
escribe `puerta-aprobada.json` con el sha256 del `package-lock.json`
normalizado a LF, y ese marcador se commitea junto con el lock. El flujo
«Resumen semanal» (su push a `main` cuenta como despliegue), «Verificar» y
`npm run desplegar` lo comparan sin red y se detienen si el lock no es el
aprobado. Un PR de dependabot queda en rojo hasta que alguien corra la puerta
sobre su rama.

**El push a `main` no publica.** Verificado el 25 de septiembre de 2026
comparando `wrangler deployments list` contra el historial de git: dos pushes
(`78977d5` y `a1c82d4`) no tienen ningun despliegue detras, y los cuatro
despliegues que existen coinciden minuto a minuto con un `npm run desplegar`.
Este Worker no esta conectado a Workers Builds, a diferencia de Indicadores
Climaticos. Asi que subir a `main` es seguro cuando no se quiere publicar, y
lo que hay que recordar es lo otro: subir no basta.

Dos piezas sostienen que no se publique de mas:

1. `src/datos/capas.ts` mantiene las capas internas en un arreglo aparte. Como
   `VITE_CAPAS_INTERNAS` se resuelve en tiempo de compilacion, el build publico
   las elimina del bundle; no basta con no dibujarlas, porque sus nombres y
   rutas viajarian igual.
2. `herramientas/podar-capas.mjs` borra de `dist/capas` todo lo que no este en
   su lista blanca. Es lista blanca y no lista negra a proposito: una capa
   nueva que nadie haya clasificado no se publica, y el script lo reporta.

Para un build interno que si deba llevarlas, que no se despliega:

```bash
VITE_CAPAS_INTERNAS=true npm run build
```

## Seguridad

- **Cabeceras** en `public/_headers`: CSP, HSTS, `X-Frame-Options: DENY`,
  `nosniff`, `Referrer-Policy` y `Permissions-Policy`. La CSP no lleva
  comodines y cada excepcion esta explicada en el propio archivo. Se probo con
  `npm run local`, que aplica las mismas cabeceras que produccion, recorriendo
  las tres colecciones y los cuatro modos.
- **georaster solo queda para el TIF de InSAR.** El 24 de septiembre de 2026
  se quito el atajo que pintaba el color verdadero de una malla de Sentinel-2
  leyendo su COG con georaster: bajo la CSP del sitio esa capa descargaba el
  archivo y no pintaba nada, porque los paquetes compilados de georaster
  necesitan `new Function`. Solo fallaba en produccion y en `npm run local`,
  nunca en `npm run dev`. El color verdadero ahora sale del mismo camino que
  los demas modos. El visor de InSAR sigue con georaster y esta sin verificar
  bajo CSP: hace falta un resultado de HyP3 para probarlo.
- **Mapas de fondo sin registro.** El 28 de septiembre de 2026 los mosaicos de
  CARTO empezaron a devolver una imagen que dice "API KEY REQUIRED", con
  codigo 200: el mapa no fallaba, se llenaba de ese cartel. Se cambiaron por
  OpenStreetMap para calles y World Imagery de Esri para satelital, las dos sin
  llave ni cuenta, y se movio la CSP en consecuencia. Si alguna vuelve a pedir
  registro, el sintoma sera el mismo: teselas que cargan con 200 y no muestran
  el mapa.
- **Una violacion de CSP esperada, y esta bien asi.** Al cargar la pagina, la
  consola registra `script-src eval` desde el bundle. Viene del polyfill de
  `globalThis` que traen los paquetes ya compilados de georaster
  (`new Function("return this")` dentro de un try/catch con vuelta a `window`).
  La CSP lo bloquea, el catch lo atrapa y no se rompe nada: comprobado el
  23/09/2026 recorriendo busqueda, mosaico y calculo completos en produccion.
  La forma de callarlo seria agregar `unsafe-eval`, que es justo lo que no se
  va a hacer por una linea de polyfill que ya tiene su alternativa.
- **Sin secretos.** La app no usa ninguno. El script de HyP3 lee las
  credenciales de Earthdata de variables de entorno o de `~/.netrc`, nunca de
  un archivo del repositorio.
- **Dependencias.** `npm audit` en cero. `georaster` pide `worker-loader`, que
  pide `webpack` 4 como peer, y npm instalaba sola esa cadena con 17
  vulnerabilidades aunque nada de ella corre: georaster publica sus bundles ya
  compilados. `.npmrc` activa `legacy-peer-deps` para no instalar peers que
  nadie pidio. Dependabot propone menores y parches cada semana; las mayores
  las decide una persona.

## Identidad visual

Paleta y tipografia de la familia de plataformas del departamento, tomadas de
SICLAR y Subcuencas: carbon profundo, acento azul `#2596be`, Inter y JetBrains
Mono auto-alojadas en `public/fonts`. Los tokens viven en `src/index.css`. Dos
ajustes por contraste WCAG AA: el color de rotulo sube a `#8c7f73` (5.05:1
contra 3.47:1 del original) y ningun texto que se lee baja de 12 px.

## Fechas

Todo dia se maneja en hora de Leon con `src/lib/fecha.ts`. Recortar la cadena
ISO daba el dia UTC, y las pasadas ascendentes de Sentinel-1, cerca de las
00:49 UTC, aparecian con la fecha del dia siguiente. El periodo que se captura
tambien se convierte a su frontera UTC antes de consultar los catalogos.

## Limitaciones conocidas

- **La rejilla no es nativa.** El analisis corre a 256, 512 o 1024 pixeles
  sobre el area, no a 10 m. Sobre el municipio, 512 significa celdas de unos
  97 por 101 m. Las cifras de superficie por clase heredan esa resolucion.
- **El mosaico es de un solo dia.** Unir dos fechas en una capa mezclaria
  terreno visto en momentos distintos, asi que la seleccion se reinicia al
  tocar una escena de otra fecha. Un mosaico que rellene huecos de nubes con
  la fecha mas cercana sigue pendiente.
- **El mosaico rinde menos de lo que sugiere el nombre.** En Leon las dos
  mallas de Sentinel-2 se traslapan casi por completo y, en la mayoria de las
  fechas, cualquiera de las dos cubre el municipio entero por si sola. El
  mosaico solo cambia el resultado cuando la fecha trae dos orbitas y cada
  toma queda incompleta: ahi pasa de 98.5 a 100 por ciento del area. En
  Landsat, la escena 028/045 cubre todo y 028/046 aporta un tercio, asi que
  unirlas no agrega nada. En Sentinel-1 cada fecha trae una sola toma, y
  cuando esa toma cubre el 40 por ciento del municipio no hay con que
  completarla.
- **Sin mascara de nubes.** El filtro de nubosidad es por escena completa; no
  se usa todavia la banda SCL para descartar pixel por pixel.
- **Sin serie de tiempo.** El modo cambio compara dos fechas; una serie con
  mas de dos sigue pendiente.
- **InSAR no se procesa en la app.** La app arma los pares y el comando; el
  procesamiento corre con `herramientas/hyp3_subsidencia.py` y necesita cuenta
  de NASA Earthdata. Esa ruta no se ha corrido de extremo a extremo.
