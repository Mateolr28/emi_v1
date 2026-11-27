// Piezas compartidas por las secciones de «Indicadores»: cifra destacada, plural y estado de carga.
import type { EstadoCarga } from './Cola'

export function Cifra({
  etiqueta,
  valor,
  nota,
  color,
}: {
  etiqueta: string
  valor: string
  nota?: string
  /** Color de la entidad (p. ej. la modalidad): borde izquierdo; el nombre siempre va en texto. */
  color?: string
}) {
  return (
    <div className="cifra" style={color ? { borderLeft: `4px solid ${color}` } : undefined}>
      <span className="cifra-etiqueta">{etiqueta}</span>
      <span className="cifra-valor">{valor}</span>
      {nota && <span className="cifra-nota">{nota}</span>}
    </div>
  )
}

/** Error o «Cargando…» de una fuente; null cuando ya hay datos. */
export function Estado<T>({ estado, nombre }: { estado: EstadoCarga<T>; nombre: string }) {
  if (estado.error && !estado.datos) {
    return (
      <p className="aviso-error" role="alert">
        No se pudo cargar {nombre}: {estado.error}
      </p>
    )
  }
  if (!estado.datos) return <p className="estado-carga">Cargando {nombre}…</p>
  return null
}

/** Aviso de que una recarga falló y lo que se ve son los datos anteriores. */
export function AvisoRecarga<T>({ estado, nombre }: { estado: EstadoCarga<T>; nombre: string }) {
  if (!estado.error || !estado.datos) return null
  return (
    <p className="aviso-error" role="alert">
      No se pudo actualizar {nombre}: {estado.error}. Se muestran los datos de la carga anterior.
    </p>
  )
}
