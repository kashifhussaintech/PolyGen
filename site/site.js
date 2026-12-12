const find = selector => document.querySelector(selector)
const api = '/api/site'
async function post(path, data) {
  const response = await fetch(api + path, {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify(data), signal: AbortSignal.timeout(14000), keepalive: true
  })
  if (!response.ok) throw new Error(String(response.status))
  return response
}
const choice = find('#analytics')
function count(event) {
  if (choice.checked) post('/metrics', {event, consent:true}).catch(()=>{})
}
try { choice.checked = localStorage.getItem('polygen.stats') === 'yes' } catch {}
count('visit')
choice.onchange = () => {
  try { localStorage.setItem('polygen.stats', choice.checked ? 'yes' : 'no') } catch {}
  count('visit')
}
document.querySelectorAll('[data-count]').forEach(link => {
  link.onclick = () => count(link.dataset.count)
})
const steps = document.querySelectorAll('.steps button')
const layers = document.querySelectorAll('.console use')
const notes = [find('#explain').textContent,
  'Run an experiment and compare the saved metrics with an earlier run.',
  'Load the trained model and inspect its prediction for a sample row.']
steps.forEach((button, i) => button.onclick = () => {
  steps.forEach((item, n) => {
    item.setAttribute('aria-pressed', String(i === n))
    layers[n].classList.toggle('lit', i === n)
  })
  find('#step').textContent = '0' + (i+1) + ' / 03'
  find('#explain').textContent = notes[i]
})
fetch(api+'/options').then(r => r.json()).then(options => {
  if (/^[1-9][0-9]{7,14}$/.test(options.whatsapp)) {
    find('#chat').href = 'https://wa.me/' + options.whatsapp + '?text=Hi%2C%20I%20found%20PolyGen%20on%20your%20website.'
    find('#chat').hidden = false
  }
  if (options.sandbox === true) {
    find('#sandbox').hidden = false
    const state = new URLSearchParams(location.search).get('test')
    if (state === 'cancelled') find('#payment').textContent = 'Test checkout cancelled.'
    if (state === 'returned') find('#payment').textContent = 'Back from test checkout. Only a signed server event can confirm a test payment.'
  }
}).catch(()=>{})
find('#checkout').onclick = async e => {
  const button = e.currentTarget
  button.disabled = true
  try {
    const response = await post('/checkout', {})
    const {url} = await response.json()
    if (new URL(url).origin !== 'https://checkout.stripe.com') throw new Error()
    location.assign(url)
  } catch {
    find('#payment').textContent = 'Test checkout is unavailable.'
    button.disabled = false
  }
}
find('#contact form').onsubmit = async e => {
  e.preventDefault()
  const form = e.currentTarget
  const submit = form.querySelector('button')
  if (submit.disabled) return
  const data = Object.fromEntries(new FormData(form))
  data.consent = form.elements.consent.checked
  submit.disabled = true
  const output = find('#result')
  output.textContent = 'Saving…'
  try {
    const result = await (await post('/leads', data)).json()
    if (result.saved !== true) throw new Error()
    output.textContent = 'Your demo request was saved. Thank you.'
    form.reset()
    count('request')
  } catch(err) {
    output.textContent = err.message === '429' ? 'Too many requests. Try again later.' :
      err.message === '422' ? 'Check your email, phone and message.' : 'Could not confirm your request. Please use the email below.'
  } finally { submit.disabled = false }
}
