export type Job = { id: string; prompt: string; status: 'queued'|'running'|'succeeded'|'failed'; provider: string; created_at: string; updated_at?: string; message?: string; asset_id?: string|null; error?: string|null }
export type Asset = { id: string; name: string; filename: string; format: string; created_at: string; size_bytes: number; storage?: string }
export type ProviderStatus = { active_provider: string; gpu_space_configured: boolean; asset_storage: string; note: string }
