import React from 'react'
import { API } from './apiBase'
import { MobileServer } from './components/MobileServer'
import ReactDOM from 'react-dom/client'
import FoundryAuthGate from './components/FoundryAuthGate'
const App = React.lazy(() => import('./App'))
import './styles.css'
import './polygen-refresh.css'
import './mobile.css'

const path = location.pathname.replace(/\/+$/, '') || '/'
const workspace = path === '/' || path === '/index.html'
const page = path === '/privacy' ? {
  title: 'Privacy Policy',
  description: 'How PolyGen handles prompts, uploads and generated models.',
  text: 'The workspace sends requests to its configured server. Generation may send prompts or images to a Hugging Face Space. The server stores job records and generated files. Use non-sensitive samples. Confirm retention, deletion procedures and the privacy contact with the operator before uploading personal data.',
} : path === '/terms' ? {
  title: 'Terms',
  description: 'Review the proposed conditions for using the PolyGen workspace.',
  text: 'Only submit material you have permission to use. Review generated geometry before relying on it. Confirm provider terms and output licensing with the operator before distributing a model.',
} : {
  title: '404 — Page not found',
  description: 'This PolyGen address does not match an available page.',
  text: 'Check the address or return to the workspace.',
}
if (!workspace) {
  document.title = page.title + ' | PolyGen'
  document.querySelector('meta[name="description"]')?.setAttribute('content', page.description)
}

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>{!workspace ? (
    <main className="info-page">
      <a href="/">PolyGen home</a>
      <h1>{page.title}</h1>
      {(path === '/privacy' || path === '/terms') && <strong>Draft for review · Pending operator approval</strong>}
      <p>{page.text}</p>
    </main>
  ) : API ? <FoundryAuthGate apiBase={API}>
    <React.Suspense fallback={<div role="status">Opening Studio…</div>}><App /></React.Suspense>
  </FoundryAuthGate> : <MobileServer />}</React.StrictMode>,
)