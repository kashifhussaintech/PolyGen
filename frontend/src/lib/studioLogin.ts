import type { PolyGenAuthTokens } from './auth'

const privateRequest: RequestInit = { cache: 'no-store', credentials: 'omit', redirect: 'error' }

// AbortController also works on WebViews without AbortSignal.timeout().
export async function usbReachable(base: string, controller = new AbortController()) {
  const timer = setTimeout(() => controller.abort(), 5000)
  try {
    const response = await fetch(base + '/health', { ...privateRequest, signal: controller.signal })
    return response.ok && await response.json() === 'ok'
  } catch {
    return false
  } finally {
    clearTimeout(timer)
  }
}

export class SignInError extends Error {}

export async function signIn(base: string, body: string, usb: boolean): Promise<PolyGenAuthTokens> {
  if (usb && !await usbReachable(base)) {
    throw new SignInError('Sign-in was not sent. When USB reconnects, enter a fresh code.')
  }
  // A failed response may already have consumed the one-time code. Never retry the POST.
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), 15000)
  try {
    const response = await fetch(base + '/auth/login', {
      ...privateRequest, method: 'POST', signal: controller.signal,
      headers: { 'Content-Type': 'application/json' }, body,
    })
    if (response.status === 401) {
      throw new SignInError('Check your owner email and password. Use a fresh PolyGen code that you have not used for recovery or sign-in.')
    }
    if (response.status === 403) throw new SignInError('Access denied (403). Check the Studio API URL and proxy origin. For local development use /api through Vite.')
    if (response.status === 429) throw new SignInError('Too many sign-in attempts. Wait 15 minutes before trying again.')
    if (response.status === 422) throw new SignInError('Check your email, password and six-digit code.')
    if (!response.ok) throw new SignInError(`Studio returned HTTP ${response.status}. Check the server terminal.`)
    const session = await response.json()
    if (!session?.user?.id || typeof session.access_token !== 'string' || !session.access_token) {
      throw new SignInError('Studio returned an invalid sign-in response. Check the server terminal.')
    }
    return session
  } catch (cause) {
    if (cause instanceof SignInError) throw cause
    if (controller.signal.aborted) throw new SignInError('Sign-in timed out. Use a fresh code when you try again.')
    if (cause instanceof SyntaxError) throw new SignInError('Studio returned an invalid sign-in response. Check the server terminal.')
    throw new SignInError(usb
      ? 'Sign-in was interrupted. Check the USB status and the PC terminal, then use a fresh code.'
      : 'Cannot reach PolyGen. Check your connection and try again.')
  } finally {
    clearTimeout(timer)
  }
}
