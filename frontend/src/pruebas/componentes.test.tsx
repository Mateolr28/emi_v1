import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'
import { Leyenda } from '../componentes/Mapa'
import TablasFlota from '../componentes/TablasFlota'
import TarjetaAlternativa from '../componentes/TarjetaAlternativa'
import { textoDiferencia, textoMargen } from '../formato'
import type { Alternativa, MovilFlota } from '../tipos'
import { asig, crearCaso, zonas } from './datos'

afterEach(cleanup)

const alternativa = (cambios: Partial<Alternativa> = {}): Alternativa => ({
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
  ...cambios,
})

const dibujar = (alt: Alternativa) =>
  render(
    <TarjetaAlternativa
      alt={alt}
      caso={crearCaso('ASISTIDA')}
      zonas={zonas}
      seleccionada={false}
      deshabilitada={false}
      onSeleccionar={() => {}}
    />,
  )

describe('tarjeta de alternativa', () => {
  it('R04 muestra los dos roles: VMD primer respondiente y ambulancia', () => {
    dibujar(
      alternativa({
        reglas: ['R04'],
        moviles: [
          asig('MOV-010', 'VMD', 'PRIMER_RESPONDIENTE_ESTABILIZACION', 6),
          asig('MOV-020', 'TAM', 'ATENCION_Y_TRASLADO', 14),
        ],
        ventaja_r04_min: 8,
        llegada_ambulancia_min: 14,
      }),
    )
    const lineas = document.querySelectorAll('.r04-linea')
    expect(lineas[0].textContent).toMatch(/1\.º MOV-010.*Primer respondiente \(estabilización\)/)
    expect(lineas[1].textContent).toMatch(/2\.º MOV-020.*Atención y traslado/)
    expect(screen.getByText(/La VMD llega 8,0 min antes/)).toBeTruthy()
  })

  it('sustituye los ids de zona de la explicación por comuna (municipio)', () => {
    dibujar(alternativa())
    expect(screen.getByText(/sale desde 05 - Castilla \(Medellín\)/)).toBeTruthy()
    expect(document.body.textContent).not.toContain('Z-MED-05-01 y llega')
  })

  it('margen 0 cumple; un exceso despreciable no se muestra como «0,0 min»', () => {
    dibujar(alternativa({ cumple: true, margen_min: 0 }))
    expect(screen.getByText(/Cumple el objetivo con 0,0 min de margen/)).toBeTruthy()
    cleanup()
    dibujar(alternativa({ cumple: false, margen_min: -0.01 }))
    expect(screen.getByText('Excede el objetivo en menos de 0,1 min')).toBeTruthy()
  })

  it('textos de margen y de diferencia', () => {
    expect(textoMargen({ cumple: false, margen_min: -2.34 })).toBe('Excede el objetivo en 2,3 min')
    expect(textoDiferencia(null)).toBe('—')
    expect(textoDiferencia(0)).toBe('Misma llegada')
    expect(textoDiferencia(1.5)).toBe('Su decisión llega 1,5 min después')
  })
})

describe('tablas de flota', () => {
  const movil: MovilFlota = {
    id_movil: 'MOV-005',
    tipo_movil: 'TAM',
    estado: 'EN_RUTA',
    id_zona_actual: 'Z-MED-05-01',
    lat: null,
    lon: null,
    min_para_liberarse: null,
    reservada: null,
  }

  it('una liberación desconocida se muestra «desconocido», no 0', () => {
    const caso = { ...crearCaso('ASISTIDA'), flota: [movil] }
    render(<TablasFlota caso={caso} zonas={zonas} />)
    expect(screen.getByText('desconocido')).toBeTruthy()
  })

  it('las pestañas se mueven con flechas y los aria-controls apuntan a paneles existentes', async () => {
    const caso = { ...crearCaso('ASISTIDA'), flota: [movil] }
    render(<TablasFlota caso={caso} zonas={zonas} />)
    for (const tab of screen.getAllByRole('tab')) {
      expect(document.getElementById(tab.getAttribute('aria-controls')!)).not.toBeNull()
    }
    const usuario = userEvent.setup()
    screen.getByRole('tab', { name: /Flota/ }).focus()
    await usuario.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: /Elegibles/ }).getAttribute('aria-selected')).toBe('true')
    expect(document.activeElement).toBe(screen.getByRole('tab', { name: /Elegibles/ }))
    await usuario.keyboard('{End}')
    expect(screen.getByRole('tab', { name: /Descartadas/ }).getAttribute('aria-selected')).toBe('true')
    await usuario.keyboard('{ArrowRight}')
    expect(screen.getByRole('tab', { name: /Flota/ }).getAttribute('aria-selected')).toBe('true')
  })
})

describe('leyenda del mapa', () => {
  it('habla de «Móvil elegida» y no usa la palabra «Alternativa»', () => {
    render(<Leyenda />)
    expect(screen.getByText(/Móvil elegida/)).toBeTruthy()
    expect(document.body.textContent).not.toMatch(/alternativa/i)
  })
})
