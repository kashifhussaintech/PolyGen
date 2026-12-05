import type { Asset } from './types'

export type AssetQualityFilter = 'all' | 'strong' | 'review' | 'attention' | 'unavailable'
export type AssetSort = 'newest' | 'oldest' | 'name' | 'quality'

export type AssetLibraryOptions = {
  query: string
  quality: AssetQualityFilter
  sort: AssetSort
}

function qualityRank(asset: Asset): number {
  if (!asset.quality_report?.available) return 0
  switch (asset.quality_report.grade?.toLowerCase()) {
    case 'strong': return 3
    case 'review': return 2
    case 'attention': return 1
    default: return 0
  }
}

function matchesQuality(asset: Asset, filter: AssetQualityFilter): boolean {
  if (filter === 'all') return true
  if (filter === 'unavailable') return !asset.quality_report?.available
  return asset.quality_report?.available === true
    && asset.quality_report.grade?.toLowerCase() === filter
}

function timestamp(asset: Asset): number {
  const parsed = Date.parse(asset.created_at)
  return Number.isFinite(parsed) ? parsed : 0
}

export function filterAndSortAssets(
  assets: Asset[],
  options: AssetLibraryOptions,
): Asset[] {
  const query = options.query.trim().toLocaleLowerCase()

  const filtered = assets.filter(asset => {
    const searchable = [
      asset.name,
      asset.filename,
      asset.format,
      asset.storage ?? '',
    ].join(' ').toLocaleLowerCase()

    return (!query || searchable.includes(query))
      && matchesQuality(asset, options.quality)
  })

  return [...filtered].sort((a, b) => {
    switch (options.sort) {
      case 'oldest':
        return timestamp(a) - timestamp(b)
      case 'name':
        return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
      case 'quality':
        return qualityRank(b) - qualityRank(a)
      case 'newest':
      default:
        return timestamp(b) - timestamp(a)
    }
  })
}
