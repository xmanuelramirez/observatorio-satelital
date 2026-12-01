// Puerta antes del merge y marcador del lock (regla R10 del portafolio, SEGURIDAD H-23, orden del MASTER del 01/12/2026).
// Mismo patron que Indices climaticos (36bba2b) y SIMEP (3a7d10d).
//
// Dos usos:
//
//   npm run puerta
//     La puerta, ANTES de que algo entre a main (merge o commit directo). Corre lo mismo que «Verificar» en GitHub, pero
//     antes y no despues:
//       auditar        npm audit --json y herramientas/auditar-dependencias.mjs (high y critical fuera de las
//                      excepciones con nombre de .audit-excepciones.json)
//       auditar:sitio  npm audit --omit=dev --audit-level=moderate (sin excepciones)
//       tsc            npx tsc -b --force
//     Este repositorio no tiene pruebas unitarias; tsc es la revision de codigo. Si todo da 0, escribe
//     puerta-aprobada.json con el sha256 del package-lock.json que paso. Ese archivo se versiona y entra a main en el
//     mismo commit que el lock. Si algo falla, no escribe nada y sale con 1.
//
//   node herramientas/puerta-antes-del-merge.mjs --verificar [--lock <ruta>] [--marcador <ruta>]
//     Lo usan el flujo «Resumen semanal» (antes de npm ci; si falla no calcula ni sube nada a main), «Verificar» y
//     `npm run desplegar`. Compara el sha256 del lock contra el del marcador. 0 si coincide; 3 si no coincide o no hay
//     marcador; 1 si no se puede leer el lock. No usa la red. --lock y --marcador existen para la prueba en seco, sin
//     tocar el lock del repositorio.
//
// El sha se toma con finales de linea normalizados a LF: con autocrlf, el mismo commit da CRLF en esta PC y LF en el
// runner de GitHub.

import { readFileSync, writeFileSync, existsSync, mkdtempSync, rmSync } from 'node:fs'
import { createHash } from 'node:crypto'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { tmpdir } from 'node:os'
import path from 'node:path'

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const args = process.argv.slice(2)
const valor = (nombre) => {
  const i = args.indexOf(nombre)
  return i >= 0 ? args[i + 1] : undefined
}
const lock = path.resolve(valor('--lock') ?? path.join(RAIZ, 'package-lock.json'))
const marcador = path.resolve(valor('--marcador') ?? path.join(RAIZ, 'puerta-aprobada.json'))
const shaLock = (ruta) => createHash('sha256').update(readFileSync(ruta, 'utf-8').replace(/\r\n/g, '\n')).digest('hex')

if (args.includes('--verificar')) {
  let actual
  try {
    actual = shaLock(lock)
  } catch (e) {
    console.log(JSON.stringify({ coincide: false, motivo: `no se pudo leer el lock: ${e.message}` }))
    process.exit(1)
  }
  if (!existsSync(marcador)) {
    console.log(JSON.stringify({ coincide: false, motivo: 'no hay marcador de puerta aprobada', lock_actual: actual }))
    console.error('R10: sin puerta aprobada para este lock. No se publica. Corre `npm run puerta` y commitea el marcador.')
    process.exit(3)
  }
  const m = JSON.parse(readFileSync(marcador, 'utf-8'))
  const coincide = actual === m.lock_sha256
  console.log(JSON.stringify({ coincide, lock_actual: actual, lock_aprobado: m.lock_sha256, puerta_del: m.fecha, commit_base: m.commit_base }))
  if (!coincide) console.error('R10: el package-lock no es el que paso la puerta. No se publica. Corre `npm run puerta` antes del merge.')
  process.exit(coincide ? 0 : 3)
}

const resultados = {}
const paso = (nombre, comando, opciones = {}) => {
  console.log(`\n== Puerta: ${nombre} (${comando})`)
  const r = spawnSync(comando, { shell: true, cwd: RAIZ, stdio: 'inherit', ...opciones })
  return r
}
const alto = (nombre, status) => {
  console.error(`\nPuerta NO aprobada: ${nombre} salio con ${status}. No se escribe el marcador; no se hace merge.`)
  process.exit(1)
}

// auditar: npm audit sale distinto de 0 cuando hay avisos; quien decide es auditar-dependencias.mjs, como en «Verificar».
const tmp = mkdtempSync(path.join(tmpdir(), 'puerta-'))
try {
  const reporte = path.join(tmp, 'audit.json')
  const audit = paso('auditar', 'npm audit --json', { stdio: ['ignore', 'pipe', 'inherit'], encoding: 'utf-8', maxBuffer: 64 * 1024 * 1024 })
  writeFileSync(reporte, audit.stdout ?? '')
  const r = spawnSync(process.execPath, [path.join(RAIZ, 'herramientas', 'auditar-dependencias.mjs'), reporte], { cwd: RAIZ, stdio: 'inherit' })
  resultados.auditar = r.status
} finally {
  rmSync(tmp, { recursive: true, force: true })
}
// Fuera del try: process.exit no corre el finally y dejaba la carpeta temporal (observacion menor de SEGURIDAD, 01/12).
if (resultados.auditar !== 0) alto('auditar', resultados.auditar)

for (const [nombre, comando] of [
  ['auditar:sitio', 'npm audit --omit=dev --audit-level=moderate'],
  ['tsc', 'npx tsc -b --force'],
]) {
  const r = paso(nombre, comando)
  resultados[nombre] = r.status
  if (r.status !== 0) alto(nombre, r.status)
}

const git = spawnSync('git', ['rev-parse', 'HEAD'], { cwd: RAIZ, encoding: 'utf-8' })
const marca = {
  regla: 'R10: puerta antes del merge (SEGURIDAD H-23, 01/12/2026)',
  fecha: new Date().toISOString(),
  lock_sha256: shaLock(lock),
  lock_normalizado: 'sha256 del texto con CRLF convertido a LF',
  commit_base: (git.stdout || '').trim(),
  node: process.version,
  pasos: resultados,
}
writeFileSync(marcador, JSON.stringify(marca, null, 2) + '\n')
console.log(`\nPuerta aprobada. Marcador -> ${path.relative(RAIZ, marcador)} (lock ${marca.lock_sha256.slice(0, 12)}). Commitealo junto con el lock.`)
