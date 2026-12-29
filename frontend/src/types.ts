export type JobInputType = 'text' | 'image'

export type Job = { id: string; prompt: string; status: 'queued'|'running'|'succeeded'|'failed'; provider: string; created_at: string; updated_at?: string; message?: string; asset_id?: string|null; error?: string|null; input_type?: JobInputType; image_filename?: string|null; image_content_type?: string|null; image_size_bytes?: number|null }

export type MeshValidation = {
  valid: boolean
  warnings?: string[]
  mesh_count: number
  vertex_count: number
  face_count: number
  is_watertight: boolean
  bounds: number[][]
}

export type AssetQualityReport = {
  available: boolean
  score?: number
  grade?: string
  mesh_count?: number
  vertex_count?: number
  face_count?: number
  watertight_mesh_count?: number
  connected_component_count?: number
  warnings?: string[]
  recommendations?: string[]
  dimensions?: number[]
  bounds?: number[][]
  error?: string
  message?: string
}

export type Asset = {
  id: string
  name: string
  filename: string
  format: string
  created_at: string
  size_bytes: number
  storage?: string
  mesh_validation?: MeshValidation | null
  quality_report?: AssetQualityReport | null
}

export type ProviderStatus = { active_provider: string; gpu_space_configured: boolean; asset_storage: string; note: string }
