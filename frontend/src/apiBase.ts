import { Capacitor } from '@capacitor/core'
import { privateApi, SERVER_KEY } from './server'

export const isAndroid = Capacitor.getPlatform() === 'android'
function getApiBase() {
  if (isAndroid) {
    try { return privateApi(localStorage.getItem(SERVER_KEY) ?? '') }
    catch { return '' }
  }
  return (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
}
export const API = getApiBase()
