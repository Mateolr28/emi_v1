// Vista de tabla: el gemelo accesible de cada gráfica (mismos números, mismo formato).

export interface DatosTabla {
  caption: string
  columnas: string[]
  filas: string[][]
}

interface Props {
  id: string
  datos: DatosTabla
}

export default function TablaDatos({ id, datos }: Props) {
  return (
    <div className="tabla-datos-caja" id={id} role="region" aria-label={datos.caption} tabIndex={0}>
      <table className="tabla-datos">
        <caption>{datos.caption}</caption>
        <thead>
          <tr>
            {datos.columnas.map((c, i) => (
              <th key={i} scope="col" className={i === 0 ? '' : 'num'}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {datos.filas.map((fila, i) => (
            <tr key={i}>
              {fila.map((celda, j) =>
                j === 0 ? (
                  <th key={j} scope="row">
                    {celda}
                  </th>
                ) : (
                  <td key={j} className="num">
                    {celda}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
