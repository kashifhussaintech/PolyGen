export const MAX_IMAGE_BYTES = 10 * 1024 * 1024
export const SUPPORTED_IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const

type ImageFileLike = Pick<File, 'name' | 'size' | 'type'>

function typeFromExtension(name: string): string | null {
  const extension = name.split('.').pop()?.toLowerCase()
  if (extension === 'png') return 'image/png'
  if (extension === 'jpg' || extension === 'jpeg') return 'image/jpeg'
  if (extension === 'webp') return 'image/webp'
  return null
}

export function validateImageFile(file: ImageFileLike): string | null {
  const declaredType = file.type.toLowerCase()
  const resolvedType = SUPPORTED_IMAGE_TYPES.includes(declaredType as typeof SUPPORTED_IMAGE_TYPES[number])
    ? declaredType
    : typeFromExtension(file.name)

  if (!resolvedType) return 'Choose a PNG, JPG, or WebP image.'
  if (file.size === 0) return 'The selected image is empty.'
  if (file.size > MAX_IMAGE_BYTES) return 'Image must be 10 MB or smaller.'
  return null
}
