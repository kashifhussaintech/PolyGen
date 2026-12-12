import { Capacitor } from '@capacitor/core'
import { privateApi, SERVER_KEY } from './server'

export const isAndroid = Capacitor.getPlatform() === 'android'
export const usbStudio = isAndroid && import.meta.env.VITE_POLYGEN_USB === '1'
function getApiBase() {
  if (isAndroid) {
    if (usbStudio) return 'https://127.0.0.1:8843/api'
    try { return privateApi(localStorage.getItem(SERVER_KEY) ?? '') }
    catch { return '' }
  }
  return (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '')
}
export const API = getApiBase()
