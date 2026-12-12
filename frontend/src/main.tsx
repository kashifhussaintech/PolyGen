import React from 'react'
import ReactDOM from 'react-dom/client'
import FoundryAuthGate from './components/FoundryAuthGate'
const App = React.lazy(() => import('./App'))
import './styles.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode><FoundryAuthGate apiBase={import.meta.env.VITE_API_BASE_URL || '/api'}>
    <React.Suspense fallback={<div role="status">Opening Studio…</div>}><App /></React.Suspense>
  </FoundryAuthGate></React.StrictMode>,
)
