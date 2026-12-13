// Supply a local GLB path, or set POLYGEN_STUDIO_TOKEN for a live smoke test.
import { readFile } from 'node:fs/promises'
import { setTimeout as wait } from 'node:timers/promises'
import { Box3 } from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'

async function generate() {
  const token = process.env.POLYGEN_STUDIO_TOKEN
  if (!token) throw Error('Set POLYGEN_STUDIO_TOKEN or supply a GLB path')
  const signal = AbortSignal.timeout(360000)
  async function request(path, body) {
    const response = await fetch('http://127.0.0.1:8000/api' + path, {
      method: body ? 'POST' : 'GET', signal, redirect: 'error',
      headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    if (!response.ok) throw Error(path + ' HTTP ' + response.status)
    return response
  }
  let job = await (await request('/jobs', { prompt: 'a red cube' })).json()
  while (['queued', 'running'].includes(job.status)) {
    await wait(2000, undefined, { signal })
    job = await (await request('/jobs/' + job.id)).json()
  }
  if (!job.asset_id) throw Error('Generation ' + job.status)
  return (await request('/assets/' + job.asset_id + '/download')).arrayBuffer()
}

const data = process.argv[2] ? new Uint8Array(await readFile(process.argv[2])).buffer : await generate()
const { scene } = await new GLTFLoader().parseAsync(data, '')
const bounds = new Box3().setFromObject(scene)
if (bounds.isEmpty() || ![...bounds.min, ...bounds.max].every(Number.isFinite)) {
  throw Error('Missing or invalid geometry')
}
console.log('Three.js loaded', scene.getObjectsByProperty('isMesh', true).length, 'meshes')
