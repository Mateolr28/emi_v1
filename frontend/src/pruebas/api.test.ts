import { afterEach, describe, expect, it, vi } from 'vitest'
import { ErrorApi, guardarDecision, obtenerCaso } from '../api'
import type { CuerpoDecision } from '../tipos'
import { crearCaso } from './datos'

afterEach(() => vi.unstubAllGlobals())

const cuerpo = { id_decision: 'a', id_sesion: 's' } as unknown as CuerpoDecision

describe('cliente de la API', () => {
  it('la URL del caso lleva modalidad=MANUAL, orden y tras_decision', async () => {
    const f = vi.fn(async (_url: string, _init?: RequestInit) => Response.json(crearCaso('MANUAL')))
    vi.stubGlobal('fetch', f)
    await obtenerCaso('ESC-01-S01', 2, 'MANUAL', 'abc')
    const [url, init] = f.mock.calls[0]
    expect(url).toContain('/api/casos/ESC-01-S01?')
    expect(url).toContain('modalidad=MANUAL')
    expect(url).toContain('orden=2')
    expect(url).toContain('tras_decision=abc')
    expect(init?.signal).toBeInstanceOf(AbortSignal) // GET con tiempo máximo
  })

  it('una respuesta correcta que no es JSON es «Respuesta inesperada del servidor.»', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('<html>', { status: 200 })))
    await expect(guardarDecision(cuerpo)).rejects.toMatchObject({
      estado: 200,
      message: 'Respuesta inesperada del servidor.',
    })
  })

  it('un caso con forma inválida se rechaza', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Response.json({ solicitud: {} })))
    await expect(obtenerCaso('S', 1, 'ASISTIDA')).rejects.toBeInstanceOf(ErrorApi)
  })

  it('un tiempo agotado es un error sin respuesta (estado 0)', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new DOMException('timeout', 'TimeoutError')
      }),
    )
    await expect(guardarDecision(cuerpo)).rejects.toMatchObject({
      estado: 0,
      message: 'El servidor tardó demasiado en responder.',
    })
  })
})
