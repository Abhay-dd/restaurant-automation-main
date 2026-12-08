import { Component } from 'react'
import Icon from './Icon'

// A crashed screen shows what happened and a way back; the navigation keeps working.
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('Screen crashed:', error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="card empty" role="alert">
        <div className="kpi-icon" style={{ margin: '0 auto 12px', width: 44, height: 44 }}><Icon name="alert" size={22} /></div>
        <h3>Sorry, this screen hit a problem</h3>
        <p className="muted-text small">That was our fault, not yours. Your data is safe. Try again, and if it keeps happening, restart the backend.</p>
        <p className="small"><code>{String(this.state.error.message || this.state.error)}</code></p>
        <div className="actions" style={{ justifyContent: 'center' }}>
          <button onClick={() => this.setState({ error: null })}>Try again</button>
          <button className="secondary" onClick={() => window.location.reload()}>Reload page</button>
        </div>
      </div>
    )
  }
}
