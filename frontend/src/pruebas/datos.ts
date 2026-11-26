import type { Caso, Modalidad } from '../tipos'
import { mapaDeZonas } from '../zonas'

export const zonas = mapaDeZonas([
  { id_zona: 'Z-MED-05-01', municipio: 'Medellín', comuna: '05 - Castilla', lat: 6.3, lon: -75.5, demanda: 'ALTA' },
])

export const asig = (id: string, tipo: string, rol: string, llegada: number) => ({
  id_movil: id,
  tipo_movil: tipo,
  rol,
  zona_origen: 'Z-MED-05-01',
  estado: 'DISPONIBLE',
  espera_min: 0,
  viaje_min: llegada,
  llegada_min: llegada,
  distancia_km: 2,
  costo: 20000,
  advertencias: [],
  desde_solicitud_min: llegada,
})

export const elegible = (id: string, tipo: string, roles: string[], llegada: number) => {
  const { rol: _rol, ...resto } = asig(id, tipo, 'X', llegada)
  void _rol
  return { ...resto, roles_permitidos: roles }
}

export function crearCaso(modalidad: Modalidad): Caso {
  const caso: Caso = {
    modalidad,
    id_escenario: 'ESC-01',
    solicitud: {
      id_solicitud: 'ESC-01-S01',
      id_zona: 'Z-MED-05-01',
      municipio: 'Medellín',
      comuna: '05 - Castilla',
      lat: 6.3,
      lon: -75.5,
      minuto_llegada: 0,
      codigo_inicial: '07',
      motivo_consulta: 'Dolor abdominal',
      discriminador: 'Intenso',
    },
    orden: 1,
    tipo_punto: 'PRINCIPAL',
    minuto: 2,
    instante: '2026-03-17T10:02:00',
    codigo_vigente: '07',
    objetivo_min: 45,
    medido_desde: 'la solicitud',
    flota: [],
    elegibles: [
      elegible('MOV-001', 'TAM', ['ATENCION_Y_TRASLADO'], 8),
      elegible('MOV-002', 'TAB', ['ATENCION_Y_TRASLADO'], 12),
      elegible('MOV-003', 'TAM', ['ATENCION_Y_TRASLADO'], 20),
    ],
    descartes: [],
  }
  if (modalidad === 'ASISTIDA') {
    caso.recomendacion = {
      descartadas: [],
      mensajes: [],
      alternativas: [
        {
          posicion: 1,
          moviles: [asig('MOV-001', 'TAM', 'ATENCION_Y_TRASLADO', 8)],
          llegada_primera_min: 8,
          cumple: true,
          margen_min: 37,
          costo_total: 20000,
          reglas: ['D02'],
          advertencias: [],
          explicacion: 'MOV-001 sale desde Z-MED-05-01 y llega en 8,0 min',
          apoyo_sugerido: null,
          ambulancia_pendiente: false,
          ventaja_r04_min: null,
          llegada_ambulancia_min: null,
        },
      ],
    }
  }
  return caso
}

