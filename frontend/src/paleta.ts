// Paleta de las gráficas (F8). Solo modo claro; superficie #ffffff.
// Las ranuras siguen el orden categórico fijo de la guía (nunca se cicla) y el color sigue a la
// ENTIDAD, no a su posición: ASISTIDA es siempre azul, MANUAL siempre naranja, etc.
// Validada con `validate_palette.js --mode light --surface #ffffff` (resultado en el README).
// Los colores de estado (bueno/aviso/crítico) viven en estilos-graficas.css, siempre con icono y texto.

export const RANURAS = {
  1: '#2a78d6', // azul
  2: '#eb6834', // naranja
  3: '#1baf7a', // aqua
  4: '#eda100', // amarillo
  5: '#e87ba4', // magenta
  6: '#008300', // verde
  7: '#6250d6', // violeta
  8: '#e34948', // rojo (no se usa: se parece a un color de estado)
} as const

export interface Entidad {
  id: string
  nombre: string
  color: string
}

const e = (id: string, nombre: string, ranura: keyof typeof RANURAS): Entidad => ({
  id,
  nombre,
  color: RANURAS[ranura],
})

export const ENTIDADES = {
  ASISTIDA: e('ASISTIDA', 'ASISTIDA', 1),
  MANUAL: e('MANUAL', 'MANUAL', 2),
  DESPACHADOR: e('despachador', 'Despachador (referencia)', 3),
  MOTOR: e('motor', 'Motor', 7),
  PRIMERA: e('primera', 'Primera llegada (VMD)', 5),
  AMBULANCIA: e('ambulancia', 'Ambulancia', 6),
  FORMULA: e('formula', 'Fórmula', 4),
  /** Distinta de Motor (ranura 7) y de Fórmula (4): magenta, que solo comparte con «Primera llegada» (otra sección). */
  MODELO: e('modelo', 'Modelo IA', 5),
  /**
   * Serie única (una sola variable nominal). Un gris neutro no pasa el piso de croma del validador, así que
   * usa la ranura 7 (violeta): ninguna otra entidad que se dibuje en esas gráficas la usa (Motor solo
   * aparece en la sección 5, plegada y con su propia leyenda). No es ASISTIDA (azul) ni un color de estado.
   */
  UNICA: e('unica', 'Valor', 7),
  /** Sus ensayos frente a la referencia (sección 5b): violeta como Motor, pareja ya validada con el despachador (ΔE 32,8); no comparten gráfica. */
  SU_DECISION: e('su-decision', 'Su decisión', 7),
} as const

/** Única forma de construir la serie única: mismo color, nombre propio. */
export const unica = (nombre: string): Entidad => ({ ...ENTIDADES.UNICA, nombre })
