import type { EntradaLeyenda } from '../servicios/analisis'

// Zonas candidatas del par 2025-2026 sobre la linea de tiempo en Color.
//
// Condicion 29 del juez (13/12/2026) y G3 de su dictamen del 14/12/2026: en esta vista no se ve ningun numero de
// zonas, hectareas ni kappa. Los conteos vienen en la leyenda y en la nota de `capa.json` porque el producto «Zonas
// de crecimiento» si los muestra; aqui se quitan, y lo que no se pueda limpiar no se muestra. La prueba de la puerta
// (`herramientas/prueba-zonas-sin-cifras.ts`) corre estas mismas funciones sobre el `capa.json` que se despliega y
// sobre formatos que el generador podria usar manana.

const NUMERO = String.raw`\d[\d.,]*`

/** Un numero seguido de «ha», «hectareas» o «zonas», o de «, relleno)» / «, contorno)», o la palabra «kappa». */
export const CIFRA_DE_ZONAS = new RegExp(
  String.raw`${NUMERO}\s*(?:ha|hect\p{L}*|zonas?)(?!\p{L})|${NUMERO}\s*,\s*(?:relleno|contorno)\)|kappa`,
  'iu',
)

export function tieneCifraDeZonas(texto: string): boolean {
  return CIFRA_DE_ZONAS.test(texto)
}

/** Quita los conteos de un rotulo de la leyenda, sea «(22, relleno)», «(22 zonas, relleno)» o «22 ha». */
export function sinCifraDeZonas(texto: string): string {
  return texto
    .replace(new RegExp(String.raw`${NUMERO}\s*(?:ha|hect\p{L}*|zonas?)(?!\p{L})\s*[,;]?\s*`, 'giu'), '')
    .replace(new RegExp(String.raw`\(\s*${NUMERO}\s*[,;]\s*`, 'g'), '(')
    .replace(new RegExp(String.raw`\(\s*${NUMERO}\s*\)`, 'g'), '')
    .replace(/\(\s*\)/g, '')
    .replace(/\s{2,}/g, ' ')
    .replace(/\s+([,)])/g, '$1')
    .trim()
}

/** Leyenda del grupo «reciente» sin conteos. Una entrada que siga trayendo cifra no se muestra. */
export function leyendaZonasPar(leyenda: EntradaLeyenda[]): EntradaLeyenda[] {
  return leyenda
    .map((e) => ({
      ...e,
      etiqueta: sinCifraDeZonas(e.etiqueta),
      detalle: e.detalle && !tieneCifraDeZonas(e.detalle) ? e.detalle : undefined,
      contorno: /contorno/i.test(e.etiqueta),
    }))
    .filter((e) => e.etiqueta !== '' && !tieneCifraDeZonas(e.etiqueta))
}

/**
 * Notas de la vista. El rotulo del juez va completo (dictamen del 30/10/2026, segunda adenda) hasta donde empieza la
 * revision, que es donde vienen los conteos; lo demas es texto fijo en renglones cortos (N-32). Una nota que siga
 * trayendo cifra no se muestra.
 */
export function notasZonasPar(notaCapa: string | undefined): string[] {
  if (!notaCapa) return []
  return [
    notaCapa.split(' Sin celdas con agua')[0].split(' Revisión a ojo')[0],
    'Sin celdas con agua (MNDWI de 0 o más) en ninguna de las dos fechas.',
    'Relleno: cambio confirmado en una revisión a ojo con Sentinel-2.',
    'Contorno: dudosa, un cambio que Sentinel-2 a 10 m no resuelve.',
    'Se muestran solo como mapa, sin superficie.',
  ].filter((n) => !tieneCifraDeZonas(n))
}
