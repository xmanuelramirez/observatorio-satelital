/**
 * G3 del juez (dictamen del 14/12/2026 sobre las condiciones 29 y 30): en la linea de tiempo en Color no se ve ningun
 * numero de zonas, hectareas ni kappa. Hallazgo 2 del mismo dictamen: el quitado dependia del formato «(N, ...)» y un
 * cambio del generador lo habria dejado pasar sin aviso. Esta prueba da rojo en ese caso.
 *
 * Corre las mismas funciones que usa la app (src/lib/zonasPar.ts):
 *   1. sobre formatos de leyenda y nota que el generador podria usar, con y sin conteos;
 *   2. sobre el `capa.json` que se va a desplegar, si esta en la carpeta que se le pasa.
 * Ademas comprueba que App.tsx use esas funciones y no vuelva a una limpieza propia.
 *
 * Uso:
 *   npx tsx herramientas/prueba-zonas-sin-cifras.ts [carpeta] [--exigir-capa]
 * `carpeta` es la raiz del sitio (dist por defecto). Con --exigir-capa, que falte
 * `apertura/crecimiento/capa.json` es rojo: asi corre en `npm run desplegar`. En «Verificar» de GitHub la capa no
 * existe (no esta en git) y solo corren los casos de formato.
 *
 * Cubre el texto que arma la app. El texto ya pintado a los cuatro tamanos se revisa con navegador antes de cada
 * despliegue; esa medicion no vive aqui porque meter un navegador a la puerta cambiaria el lock aprobado.
 */
import { existsSync, readFileSync } from 'node:fs'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import type { EntradaLeyenda } from '../src/servicios/analisis'
import { leyendaZonasPar, notasZonasPar, sinCifraDeZonas, tieneCifraDeZonas } from '../src/lib/zonasPar'

const RAIZ = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const args = process.argv.slice(2)
const exigirCapa = args.includes('--exigir-capa')
const carpeta = resolve(RAIZ, args.find((a) => !a.startsWith('--')) ?? 'dist')

const fallas: string[] = []
const falla = (m: string) => fallas.push(m)

function revisarVista(leyenda: EntradaLeyenda[], nota: string | undefined, origen: string) {
  const ley = leyendaZonasPar(leyenda)
  const notas = notasZonasPar(nota)
  for (const t of [...ley.flatMap((e) => [e.etiqueta, e.detalle ?? '']), ...notas]) {
    if (tieneCifraDeZonas(t)) falla(`${origen}: se veria «${t}»`)
  }
  return { ley, notas }
}

// 1. El detector reconoce lo que debe y deja pasar fechas y medidas que no son de zonas.
const conCifra = [
  '(22, relleno)', 'Dudosa (50, contorno)', '(22 zonas, relleno)', '180 de 180 zonas', '3.4 ha', '1,250 hectáreas',
  'acuerdo kappa de 0.62', 'Kappa 0.62', '22 zona',
]
const sinCifra = [
  'Cambio reciente: zonas candidatas de cambio de cobertura entre 20/09/2025 y 22/09/2026, misma fase de lluvias.',
  'Contorno: dudosa, un cambio que Sentinel-2 a 10 m no resuelve.',
  'Sin celdas con agua (MNDWI de 0 o más) en ninguna de las dos fechas.',
  'Cambio confirmado, sep-2025 a sep-2026 (relleno)',
]
for (const t of conCifra) if (!tieneCifraDeZonas(t)) falla(`el detector no ve la cifra en «${t}»`)
for (const t of sinCifra) if (tieneCifraDeZonas(t)) falla(`el detector marca como cifra «${t}»`)

// 2. Formatos de leyenda: el de hoy y los que podria traer el generador. Se limpian y se conservan.
const AMARILLO = '#ffd60a'
const formatos: [string, string, boolean][] = [
  ['Cambio confirmado, sep-2025 a sep-2026 (22, relleno)', 'Cambio confirmado, sep-2025 a sep-2026 (relleno)', false],
  ['Dudosa (50, contorno)', 'Dudosa (contorno)', true],
  ['Cambio confirmado (22 zonas, relleno)', 'Cambio confirmado (relleno)', false],
  ['Dudosa (50 zonas; 41.3 ha, contorno)', 'Dudosa (contorno)', true],
  ['Dudosa: 50 zonas, contorno', 'Dudosa: contorno', true],
  ['Cambio confirmado (22)', 'Cambio confirmado', false],
  ['Cambio confirmado, 12.5 ha (relleno)', 'Cambio confirmado, (relleno)', false],
]
for (const [entrada, esperado, contorno] of formatos) {
  const [e] = leyendaZonasPar([{ color: AMARILLO, etiqueta: entrada }])
  if (!e) falla(`«${entrada}»: la entrada desaparece de la leyenda`)
  else {
    if (tieneCifraDeZonas(e.etiqueta)) falla(`«${entrada}» queda «${e.etiqueta}»`)
    if (e.etiqueta !== esperado) falla(`«${entrada}» queda «${e.etiqueta}», se esperaba «${esperado}»`)
    if (!!e.contorno !== contorno) falla(`«${entrada}»: contorno ${!!e.contorno}, se esperaba ${contorno}`)
  }
}
if (sinCifraDeZonas('(22, relleno)') !== '(relleno)') falla('sinCifraDeZonas no limpia «(22, relleno)»')

// 3. Notas: el rotulo del juez pasa; si un dia trae conteos o kappa antes de «Revisión a ojo», no se muestra.
const rotulo = 'Cambio reciente: zonas candidatas de cambio de cobertura (pérdida de vegetación o aumento de firma ' +
  'construida) entre 20/09/2025 y 22/09/2026, misma fase de lluvias. No es obra confirmada ni superficie urbanizada.'
const notaHoy = `${rotulo} Sin celdas con agua (MNDWI de 0 o más) en ninguna de las dos fechas. Revisión a ojo con ` +
  'Sentinel-2 de las mismas fechas: 180 de 180 zonas. 22 son cambio confirmado (relleno), 50 son dudosas (contorno). ' +
  'El juez midió un acuerdo kappa de 0.62.'
const hoy = revisarVista([], notaHoy, 'nota de hoy')
if (hoy.notas[0] !== rotulo) falla('el rótulo del juez no llega completo a la nota')
revisarVista([], 'Cambio reciente: 180 zonas candidatas, 683 ha, kappa 0.62. Sin celdas con agua.', 'nota con conteos')
revisarVista([], 'Cambio reciente: zonas candidatas (kappa 0.62) entre 2025 y 2026.', 'nota con kappa')
if (notasZonasPar('Cambio reciente: 180 zonas, 683 ha.').some((n) => n.startsWith('Cambio reciente'))) {
  falla('un rótulo con conteos se mostraría')
}

// 4. El capa.json que se despliega.
const rutaCapa = join(carpeta, 'apertura', 'crecimiento', 'capa.json')
let capaRevisada = false
if (existsSync(rutaCapa)) {
  const capa = JSON.parse(readFileSync(rutaCapa, 'utf-8')) as {
    notas?: string[]
    grupos?: { id: string; imagen?: string; leyenda: EntradaLeyenda[] }[]
  }
  const grupo = capa.grupos?.find((g) => g.id === 'reciente' && g.imagen)
  const nota = (capa.notas ?? []).find((n) => n.startsWith('Cambio reciente:'))
  if (!grupo) falla(`${rutaCapa}: no trae el grupo «reciente» con imagen`)
  else {
    const { ley, notas } = revisarVista(grupo.leyenda, nota, rutaCapa)
    if (ley.length !== grupo.leyenda.length) falla(`${rutaCapa}: la leyenda pierde entradas al limpiarse`)
    if (!ley.some((e) => e.contorno)) falla(`${rutaCapa}: ninguna entrada queda como contorno`)
    if (!nota || notas.length === 0 || !notas[0].startsWith('Cambio reciente:')) {
      falla(`${rutaCapa}: la nota «Cambio reciente» no llega a la vista`)
    }
    console.log(`Leyenda en la vista: ${ley.map((e) => `«${e.etiqueta}»`).join(', ')}`)
  }
  capaRevisada = true
} else if (exigirCapa) {
  falla(`no existe ${rutaCapa}: la puerta del despliegue la exige`)
} else {
  console.log(`Sin ${rutaCapa} (no está en git): solo se revisan los formatos.`)
}

// 5. La app usa estas funciones y no una limpieza propia.
const app = readFileSync(join(RAIZ, 'src', 'App.tsx'), 'utf-8')
if (!/from '\.\/lib\/zonasPar'/.test(app)) falla('App.tsx no importa lib/zonasPar')
if (/etiqueta\.replace\(/.test(app)) falla('App.tsx limpia la leyenda por su cuenta')

if (fallas.length > 0) {
  console.error(`\nG3 en rojo: ${fallas.length} falla(s).`)
  for (const f of fallas) console.error(`- ${f}`)
  process.exit(1)
}
console.log(`G3 en verde: sin cifras de zonas, hectáreas ni kappa${capaRevisada ? ', también en el capa.json a desplegar' : ''}.`)
