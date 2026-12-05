import { describe, expect, it } from 'vitest'
import { filterAndSortAssets } from './asset-library'
import type { Asset } from './types'

const assets: Asset[] = [
  {
    id: 'older', name: 'Wooden chair', filename: 'chair.glb', format: 'GLB',
    created_at: '2026-12-01T10:00:00Z', size_bytes: 1024, storage: 'local',
    quality_report: { available: true, grade: 'review', score: 74 },
  },
  {
    id: 'newer', name: 'Crystal', filename: 'crystal.glb', format: 'GLB',
    created_at: '2026-12-04T10:00:00Z', size_bytes: 2048, storage: 'cloudflare_r2',
    quality_report: { available: true, grade: 'strong', score: 96 },
  },
  {
    id: 'legacy', name: 'Robot', filename: 'robot.obj', format: 'OBJ',
    created_at: '2026-12-02T10:00:00Z', size_bytes: 512, storage: 'local',
    quality_report: null,
  },
]

describe('filterAndSortAssets', () => {
  it('searches names and filenames without case sensitivity', () => {
    expect(filterAndSortAssets(assets, {
      query: 'CHAIR', quality: 'all', sort: 'newest',
    }).map(asset => asset.id)).toEqual(['older'])
  })

  it('filters by quality grade and includes legacy reports as unavailable', () => {
    expect(filterAndSortAssets(assets, {
      query: '', quality: 'strong', sort: 'newest',
    }).map(asset => asset.id)).toEqual(['newer'])
    expect(filterAndSortAssets(assets, {
      query: '', quality: 'unavailable', sort: 'newest',
    }).map(asset => asset.id)).toEqual(['legacy'])
  })

  it('sorts by newest, oldest, name, and quality', () => {
    expect(filterAndSortAssets(assets, {
      query: '', quality: 'all', sort: 'newest',
    }).map(asset => asset.id)).toEqual(['newer', 'legacy', 'older'])
    expect(filterAndSortAssets(assets, {
      query: '', quality: 'all', sort: 'oldest',
    }).map(asset => asset.id)).toEqual(['older', 'legacy', 'newer'])
    expect(filterAndSortAssets(assets, {
      query: '', quality: 'all', sort: 'name',
    }).map(asset => asset.id)).toEqual(['newer', 'legacy', 'older'])
    expect(filterAndSortAssets(assets, {
      query: '', quality: 'all', sort: 'quality',
    }).map(asset => asset.id)).toEqual(['newer', 'older', 'legacy'])
  })

  it('does not mutate the source asset array', () => {
    const original = [...assets]
    filterAndSortAssets(assets, { query: '', quality: 'all', sort: 'name' })
    expect(assets).toEqual(original)
  })

  it('returns an empty list when no assets match', () => {
    expect(filterAndSortAssets(assets, {
      query: 'does-not-exist', quality: 'all', sort: 'newest',
    })).toEqual([])
  })
})
