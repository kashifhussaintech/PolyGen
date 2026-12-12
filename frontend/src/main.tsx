import React from 'react'
import { API } from './apiBase'
import { MobileServer } from './components/MobileServer'
import ReactDOM from 'react-dom/client'
import FoundryAuthGate from './components/FoundryAuthGate'
const App = React.lazy(() => import('./App'))
import './styles.css'
import './polygen-refresh.css'
import './mobile.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>{API ? <FoundryAuthGate apiBase={API}>
    <React.Suspense fallback={<div role="status">Opening Studio…</div>}><App /></React.Suspense>
  </FoundryAuthGate> : <MobileServer />}</React.StrictMode>,
)