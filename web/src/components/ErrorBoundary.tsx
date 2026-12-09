// SPDX-License-Identifier: GPL-3.0-or-later
// A render error anywhere in the app used to leave a blank page until a reload. This catches it, says what
// broke, and offers to carry on (the work the server does, like rendering previews, goes on regardless).
import React from 'react'

type State = { error: Error | null }

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { error: null }
  static getDerivedStateFromError(error: Error): State { return { error } }
  componentDidCatch(error: Error, info: React.ErrorInfo) { console.error('LPL: render error', error, info.componentStack) }
  render() {
    const e = this.state.error
    if (!e) return this.props.children
    return (
      <div role="alert" style={{ padding: 32, maxWidth: 640, margin: '10vh auto', display: 'flex', flexDirection: 'column', gap: 14, color: '#ddd', fontFamily: 'system-ui, sans-serif' }}>
        <span style={{ fontSize: 19, fontWeight: 500 }}>Something in LPL broke on screen</span>
        <span style={{ lineHeight: 1.5, opacity: 0.8 }}>Nothing is lost: what the server was doing (renders, syncs) carries on. Try again, or reload the page.</span>
        <code style={{ fontSize: 12, opacity: 0.6, whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{e.message}</code>
        <div style={{ display: 'flex', gap: 8 }}>
          <button className="btn" onClick={() => this.setState({ error: null })}>Try again</button>
          <button className="btn primary" onClick={() => location.reload()}>Reload</button>
        </div>
      </div>
    )
  }
}
