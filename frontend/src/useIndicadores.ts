// Carga manual de los datos de «Indicadores»: al abrir la vista y cada vez que se pulsa «Actualizar»
// (equivalente a la actualización manual de un tablero). Mientras recarga conserva lo anterior; si una
// fuente falla en una recarga, conserva sus datos anteriores y deja el error a la vista (aviso).
import { useCallback, useEffect, useRef, useState } from 'react'
import { obtenerBanco, obtenerDecisiones, obtenerIndicadores, obtenerModelos } from './api'
import type { EstadoCarga } from './componentes/Cola'
import { validarDecisiones } from './indicadores'
import type { Decision, EstadoModelos, Indicadores, ResumenBanco } from './tipos'

const inicial = <T>(): EstadoCarga<T> => ({ cargando: true, error: null, datos: null })
const mensaje = (e: unknown) => (e instanceof Error ? e.message : 'Ocurrió un error inesperado.')

export interface DatosIndicadores {
  decisiones: EstadoCarga<Decision[]>
  /** Decisiones recibidas que se descartaron por no tener los campos mínimos. */
  descartadas: number
  banco: EstadoCarga<ResumenBanco>
  indicadores: EstadoCarga<Indicadores>
  modelos: EstadoCarga<EstadoModelos>
  /** Hora de la última carga terminada (con o sin errores parciales); null si aún no hubo ninguna. */
  ultimaCarga: Date | null
  /** Alguna fuente falló en la última carga terminada. */
  ultimaConErrores: boolean
  cargando: boolean
  actualizar: () => void
}

export function useIndicadores(): DatosIndicadores {
  const [decisiones, setDecisiones] = useState<EstadoCarga<Decision[]>>(inicial)
  const [descartadas, setDescartadas] = useState(0)
  const [banco, setBanco] = useState<EstadoCarga<ResumenBanco>>(inicial)
  const [indicadores, setIndicadores] = useState<EstadoCarga<Indicadores>>(inicial)
  const [modelos, setModelos] = useState<EstadoCarga<EstadoModelos>>(inicial)
  const [ultimaCarga, setUltimaCarga] = useState<Date | null>(null)
  const [ultimaConErrores, setUltimaConErrores] = useState(false)
  const [cargando, setCargando] = useState(true)
  const ronda = useRef(0)

  // Pide las cuatro fuentes. Cada una falla por separado (un error no tapa las demás) y conserva
  // sus datos anteriores si falla. Solo actualiza estado cuando llegan las respuestas. Resuelve a
  // `true` si la fuente cargó bien.
  const lanzar = useCallback((vigente: () => boolean) => {
    const aplicar =
      <T>(set: (f: (e: EstadoCarga<T>) => EstadoCarga<T>) => void) =>
      (p: Promise<T>): Promise<boolean> =>
        p
          .then((datos) => {
            if (vigente()) set(() => ({ cargando: false, error: null, datos }))
            return true
          })
          .catch((e) => {
            if (vigente()) set((previo) => ({ cargando: false, error: mensaje(e), datos: previo.datos }))
            return false
          })
    const pedirDecisiones = obtenerDecisiones().then((lista) => {
      const r = validarDecisiones(lista)
      if (vigente()) setDescartadas(r.descartadas)
      return r.validas
    })
    void Promise.all([
      aplicar(setDecisiones)(pedirDecisiones),
      aplicar(setBanco)(obtenerBanco()),
      aplicar(setIndicadores)(obtenerIndicadores()),
      aplicar(setModelos)(obtenerModelos()),
    ]).then((resultados) => {
      if (!vigente()) return
      setUltimaCarga(new Date())
      setUltimaConErrores(resultados.some((ok) => !ok))
      setCargando(false)
    })
  }, [])

  const actualizar = useCallback(() => {
    const mia = ++ronda.current
    setCargando(true)
    lanzar(() => mia === ronda.current)
  }, [lanzar])

  useEffect(() => {
    let vivo = true // descarta respuestas tardías tras desmontar
    const mia = ++ronda.current
    lanzar(() => vivo && mia === ronda.current)
    return () => {
      vivo = false
    }
  }, [lanzar])

  return { decisiones, descartadas, banco, indicadores, modelos, ultimaCarga, ultimaConErrores, cargando, actualizar }
}
