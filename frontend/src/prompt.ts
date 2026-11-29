export function isPromptValid(prompt: string): boolean {
  const value = prompt.trim()
  return value.length >= 8 && value.length <= 1200
}
