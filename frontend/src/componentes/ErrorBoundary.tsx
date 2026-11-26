import { Component, type ErrorInfo, type ReactNode } from 'react'

interface Props {
  children: ReactNode
}

interface Estado {
  fallo: boolean
}

/** Última red de seguridad: un error de dibujo no deja la pantalla en blanco. */
export default class ErrorBoundary extends Component<Props, Estado> {
  state: Estado = { fallo: false }

  static getDerivedStateFromError(): Estado {
    return { fallo: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Error de la interfaz:', error, info.componentStack)
  }

  render() {
    if (!this.state.fallo) return this.props.children
    return (
      <div className="centro-vacio" role="alert">
        <h2>Algo salió mal</h2>
        <p className="aviso-error">La pantalla encontró un error inesperado.</p>
        <p>Recargue la página para continuar. Las decisiones ya guardadas no se pierden.</p>
        <button type="button" className="boton-primario" onClick={() => window.location.reload()}>
          Recargar la página
        </button>
      </div>
    )
  }
}
