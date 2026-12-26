/** @typedef {{settings:HTMLFormElement,composer:HTMLFormElement,account:HTMLDialogElement,credentials:HTMLFieldSetElement,prefs:HTMLFieldSetElement,save:HTMLButtonElement,fresh:HTMLButtonElement,profile:HTMLButtonElement,preview:HTMLButtonElement}} Controls */
/**
 * @template {string} K
 * @param {K} id
 * @returns {K extends keyof Controls ? Controls[K] : HTMLElement}
 */
function $(id) {
  return /** @type {K extends keyof Controls ? Controls[K] : HTMLElement} */ (document.getElementById(id))
}
const store = sessionStorage
const form = $('settings'), fields = /** @type {HTMLFormControlsCollection & Record<string, HTMLInputElement>} */ (form.elements)
const input = $('composer').querySelector('textarea')
let mode, snapshot, decision, busy = false, generation = 0
let pending = JSON.parse(store.pending || 'null')
let token = store.token

function add(parent, tag, text, css = '') {
  const el = document.createElement(tag)
  el.textContent = text
  el.className = css
  parent.append(el)
  return el
}
function button(parent, text, action) {
  const el = add(parent, 'button', text)
  el.onclick = action
  return el
}
const narrow = matchMedia('(max-width: 1099px)')
const thread = $('thread'), intro = $('intro')
const historyRows = new Map(), restaurants = new Map(), orders = new Map()
let profile, activePanel, previousFocus
function panels(next = '') {
  if (next && !activePanel) previousFocus = document.activeElement
  activePanel = narrow.matches ? next : ''
  $('workspace').dataset.panel = activePanel
  $('veil').hidden = !activePanel
  for (const id of ['nav','receipt']) {
    $(id).inert = narrow.matches ? activePanel !== id : id === 'nav' && $('workspace').classList.contains('collapsed')
  }
  thread.parentElement.inert = !!activePanel
  $('hamburger').setAttribute('aria-expanded',String(!$('nav').inert))
  $('basket').setAttribute('aria-expanded',String(!$('receipt').inert))
  if (activePanel) $(activePanel).querySelector('button').focus()
  else if (previousFocus) {
    previousFocus.focus()
    previousFocus = null
  }
}
$('hamburger').onclick = () => {
  if (!narrow.matches) $('workspace').classList.toggle('collapsed')
  panels('nav')
}
$('basket').onclick = () => {
  panels('receipt')
  sync()
}
$('veil').onclick = $('closeCart').onclick = () => panels()
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && activePanel && !$('account').open) panels()
})
narrow.onchange = () => panels()
panels()
$('orders').onclick = () => {
  panels('receipt')
  $('tracking').focus()
  sync()
}
function renderHistory() {
  const list = $('history')
  list.replaceChildren()
  let last
  for (const [id,row] of [...historyRows].reverse()) {
    if (row.date !== last) add(list,'small',last = row.date)
    const link = button(list,row.title,() => switchChat(id))
    if (id === store.conversation) link.setAttribute('aria-current','true')
  }
  if (!list.children.length) add(list,'small','Chats appear here during this visit.')
}
function switchChat(id) {
  if (busy || pending) return
  const current = historyRows.get(store.conversation)
  if (current) current.nodes = [...thread.children]
  clearDecision()
  snapshot = null
  if (id) store.conversation = id
  else store.removeItem('conversation')
  thread.replaceChildren(...(historyRows.get(id)?.nodes || [intro]))
  input.value = ''
  panels()
  renderHistory()
  controls()
  refresh()
}
$('fresh').onclick = () => switchChat()
const photos = [/biryani/i,/paneer (curry|masala|butter)/i,/dosa/i,/idli/i,/fried rice/i,/noodles/i,/pizza/i,/burger/i,/\bdal\b/i,/thali/i,/chaat/i,/gulab jamun/i,/fish fry/i,/salad/i,/mango lassi/i,/naan/i]
function thumbnail(parent,item,cuisine) {
  const index = photos.findIndex(pattern => pattern.test(item.name))
  const photo = add(parent,'span','','photo photo' + index)
  photo.title = index < 0 ? 'Serving plate' : 'Illustrative photo · ' + (cuisine || 'serving suggestion')
  photo.setAttribute('aria-hidden','true')
}
const labels = {
  view_cart:'Checking your cart', search_restaurants:'Searching nearby restaurants',
  get_menu:'Reading the menu', add_to_cart:'Adding to your cart', edit_cart:'Updating your cart',
  preview_order:'Preparing your order preview', place_order:'Placing your order',
  track_order:'Tracking your order', cancel_order:'Cancelling your order',
  approve_cart_budget:'Updating your budget'
}
function trace(parent,{tool,outcome}) {
  const failed = outcome === 'error'
  const row = add(parent,'details','',failed ? 'error' : 'success')
  add(row,'summary',(failed ? '! ' : outcome === 'success' ? '✓ ' : '◇ ') + (labels[tool] || 'Checking order details'))
  add(row,'small',tool + ' ' + outcome)
}
function message(parent,text,error) {
  const body = add(parent,'div','',error ? 'error' : '')
  let list
  for (const line of text.split('\n')) {
    const bullet = line.match(/^\s*([-*]|\d+\.)\s+/)
    const tag = bullet && (bullet[1].endsWith('.') ? 'ol' : 'ul')
    if (!tag) list = null
    else if (list?.localName !== tag) list = add(body,tag,'')
    const el = add(list || body,list ? 'li' : /^#{1,4} /.test(line) ? 'h3' : 'p','')
    line.slice(bullet?.[0].length || 0).replace(/^#{1,4} /,'').split(/(\*\*.+?\*\*|`[^`]+`)/g).forEach((part,i) => {
      if (!(i%2)) el.append(part)
      else if (part.startsWith('`')) add(el,'code',part.slice(1,-1))
      else add(el,'strong',part.slice(2,-2))
    })
  }
}
function showProfile(p) {
  profile = p
  $('avatar').textContent = p.city[0]
  $('identity').textContent = p.city + ' · ' + p.diet
}

function signOut() {
  store.removeItem('token')
  store.removeItem('conversation')
  store.removeItem('pending')
  location.reload()
}
async function api(path, body, method = 'POST', stream = false) {
  const headers = {'Content-Type':'application/json'}
  if (token) headers.Authorization = 'Bearer ' + token
  if (stream) headers.Accept = 'application/x-ndjson'
  const response = await fetch('/api/' + path, {
    headers, method: body ? method : 'GET', body: JSON.stringify(body),
    signal: AbortSignal.timeout(60000)
  })
  if (response.status === 401 && token) signOut()
  if (!response.ok) {
    const data = await response.json()
    const error = new Error(data.errors?.map(e => e.field + ': ' + e.code).join(', ') || data.detail)
    throw Object.assign(error,{status:response.status})
  }
  if (stream) return response
  if (response.status !== 204) return response.json()
}

function account(next) {
  mode = next
  $('issue').textContent = ''
  $('credentials').hidden = $('credentials').disabled = mode === 'profile'
  $('prefs').hidden = $('prefs').disabled = mode === 'login'
  fields.password.minLength = mode === 'signup' ? 15 : 1
  fields.password.autocomplete = mode === 'signup' ? 'new-password' : 'current-password'
  fields.password.placeholder = mode === 'signup' ? 'At least 15 characters' : ''
  $('title').textContent = $('save').textContent = {login:'Sign in',signup:'Create account',profile:'Save profile'}[mode]
  $('toggle').textContent = {login:'Create account',signup:'Back to sign in',profile:'Cancel'}[mode]
}
$('toggle').onclick = () => mode === 'profile' ? $('account').close() : account(mode === 'login' ? 'signup' : 'login')
$('reset').onclick = fields.city.onchange = () => {
  for (const key of ['label','lat','lng']) fields[key].value = ''
}
$('profile').onclick = async () => {
  try {
    const p = await api('profile')
    panels()
    account('profile')
    for (const key of ['city','diet','budget']) fields[key].value = p[key]
    fields.allergens.value = p.allergens.join(', ')
    for (const key of ['label','lat','lng']) fields[key].value = p.address[key]
    $('account').showModal()
  } catch { $('status').textContent = 'Could not load profile.' }
}
$('logout').onclick = async () => {
  try { await api('auth/logout', {}) } finally { signOut() }
}
form.onsubmit = async event => {
  event.preventDefault()
  $('save').disabled = true
  try {
    /** @type {Record<string, string|number|string[]|object>} */
    const data = Object.fromEntries(new FormData(form))
    if (mode !== 'login') {
      const {label,lat,lng} = data
      if ((label || lat || lng) && !(label && lat && lng)) throw Error('Enter the label and both coordinates.')
      data.address = label ? {label,lat:+lat,lng:+lng} : null
      delete data.label
      delete data.lat
      delete data.lng
      data.budget = +data.budget
      data.allergens = String(data.allergens).split(',').map(a => a.trim()).filter(Boolean)
    }
    if (mode === 'profile') {
      await api('profile',data,'PATCH')
      $('account').close()
      clearDecision()
      await refresh()
    } else {
      store.token = (await api('auth/' + mode,data)).token
      location.reload()
    }
  } catch (error) { $('issue').textContent = error.message }
  finally { $('save').disabled = false }
}

function clearDecision() {
  decision = null
  $('decision').replaceChildren()
  schedulePoll()
}
function controls() {
  const blocked = busy || !!pending || !snapshot
  $('composer').inert = $('cart').inert = $('thread').inert = blocked
  $('fresh').disabled = $('history').inert = blocked
  $('composer').querySelector('button').disabled = blocked || !input.value.trim()
  $('profile').disabled = busy || !!pending
  $('preview').disabled = blocked || !snapshot.cart.items.length || !!snapshot.cart.conflicts.length
  $('retry').hidden = !pending || busy
}
function showState(state) {
  const previous = snapshot
  snapshot = state
  if (profile?.revision !== state.revision) api('profile').then(p => {
    if (snapshot?.revision === p.revision) {
      showProfile(p)
      renderCart(snapshot.cart)
    }
  }).catch(() => { profile = null })
  const {cart,tracking} = state
  if (!previous || previous.revision !== state.revision || JSON.stringify(previous.cart) !== JSON.stringify(cart)) {
    if (previous?.revision !== state.revision) profile = null
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
    renderCart(cart)
    if (previous && !reduced && previous.cart.items.length !== cart.items.length) {
      $('cart').animate([{opacity:.65, transform:'translateY(4px)'},{opacity:1,transform:'none'}],180)
    }
  }
  if (decision && decision.reply_id !== state.approval) clearDecision()
  controls()
  if (previous && JSON.stringify(previous.tracking) === JSON.stringify(tracking)) return
  renderTracking(state)
}
function renderCart(cart) {
  const box = $('cart')
  box.classList.remove('loading')
  $('basket').textContent = 'Your Feast · ' + cart.items.reduce((n,i) => n+i.quantity,0)
  box.replaceChildren()
  if (!cart.items.length) {
    add(box,'h3','Your feast awaits.','empty')
    add(box,'small','Your cart is empty.')
  } else add(box,'h3',restaurants.get(cart.restaurant_id) || cart.restaurant_id)
  for (const item of cart.items) {
    const line = add(box,'div','','line')
    thumbnail(line,item)
    add(line,'b',item.quantity + ' × ' + item.name + ' · ₹' + item.line_total)
    add(line,'small',item.dish_id + ' · ₹' + item.unit_price + ' each')
    for (const delta of [-1,1]) {
      const control = button(line,delta < 0 ? '−' : '+',() => send('Set quantity of ' + item.dish_id + ' to ' + (item.quantity + delta)))
      control.disabled = item.quantity + delta < 1
      control.setAttribute('aria-label',(delta < 0 ? 'Decrease ' : 'Increase ') + item.name)
    }
    button(line,'Remove',() => send('Remove ' + item.dish_id))
  }
  if (cart.items.length) add(box,'small','Subtotal ₹' + cart.items.reduce((n,i) => n+i.line_total,0))
  add(box,'h3','Total ₹' + cart.total)
  add(box,'small','Budget ₹' + cart.effective_max_total + (cart.eta_minutes == null ? '' : ' · ' + cart.eta_minutes + ' min'))
  for (const conflict of cart.conflicts) add(box,'p',conflict.message,'error')
  add(box,'small',cart.effective_diets.join(', ') + (cart.effective_allergens.length ? ' · Avoid ' + cart.effective_allergens.join(', ') : ''))
  if (profile) add(box,'small','Deliver to ' + profile.address.label)
}
function renderTracking(state) {
  const {tracking} = state
  const track = $('tracking')
  track.replaceChildren()
  if (tracking) {
    add(track,'h3','Latest order · ₹' + state.order_total)
    orders.set(tracking.order_id,state.order_total)
    const timeline = add(track,'ol','','timeline')
    for (const step of tracking.status === 'CANCELLED' ? ['CANCELLED'] : ['PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED']) {
      const point = add(timeline,'li',step.replaceAll('_',' '))
      if (tracking.events.some(e => e.status === step)) point.className = 'success'
      if (step === tracking.status) point.setAttribute('aria-current','step')
    }
    add(track,'small','Tracking ID ' + tracking.order_id)
    if (tracking.eta_minutes != null) add(track,'small',tracking.eta_minutes + ' min remaining')
    add(track,'small',tracking.can_cancel ? 'Cancellation available' : 'Cancellation closed')
    for (const [id,total] of orders) if (id !== tracking.order_id) add(track,'small','Earlier this visit · ₹' + total + ' · ' + id)
  } else add(track,'small','No previous orders.')
}
let pollTimer
function schedulePoll() {
  clearTimeout(pollTimer)
  const status = snapshot?.tracking?.status
  const activeOrder = status && status !== 'DELIVERED' && status !== 'CANCELLED'
  if (!document.hidden && (decision || activeOrder)) {
    pollTimer = setTimeout(sync, 10000)
  }
}
function sync() {
  if (!busy && !document.hidden) refresh()
}
async function refresh() {
  clearTimeout(pollTimer)
  const ticket = ++generation
  try {
    const state = await api('state' + (store.conversation ? '?conversation_id=' + store.conversation : ''))
    if (ticket !== generation) return
    showState(state)
    schedulePoll()
    if (!pending) $('status').textContent = ''
    return state
  } catch (error) {
    if (ticket !== generation) return
    clearDecision()
    snapshot = null
    controls()
    if (error.status === 404) {
      store.removeItem('conversation')
      return refresh()
    }
    $('status').textContent = 'Connection lost. '
    button($('status'),'Refresh cart',sync)
  }
}
function approval(data) {
  decision = data
  schedulePoll()
  const box = $('decision')
  const preview = data.preview
  panels('receipt')
  box.classList.toggle('high',data.approval === 'second' || !!preview?.requires_second_approval)
  if (box.classList.contains('high')) add(box,'strong',data.approval === 'second' ? 'Final approval required' : 'Two approvals required')
  if (preview) {
    restaurants.set(preview.restaurant.restaurant_id,preview.restaurant.name)
    add(box,'h3',preview.restaurant.name)
    for (const row of preview.cart.items) add(box,'div',row.quantity + ' × ' + row.name + ' · ₹' + row.line_total)
    add(box,'b','Total ₹' + preview.cart.total + ' · ' + preview.cart.eta_minutes + ' min')
    add(box,'p','Deliver to ' + preview.destination_label)
  }
  const expiry = Date.parse(preview?.expires_at || data.expires_at)
  add(box,'small','Expires ' + new Date(expiry).toLocaleTimeString())
  setTimeout(() => { if (decision === data) clearDecision() }, Math.max(0,expiry - Date.now()))
  if (data.approval === 'budget') {
    const amount = add(add(box,'label','Temporary budget (₹)'), 'input','')
    amount.type = 'number'
    amount.min = amount.value = data.total
    amount.max = 100000
    amount.required = true
    button(box,'Approve budget',() => amount.reportValidity() && send('Approve budget ' + amount.valueAsNumber))
  } else {
    button(box,preview ? 'Confirm order' : 'Confirm again · ₹' + data.total,() => send('yes')).className = 'primary'
  }
  button(box,preview ? 'Cancel preview' : 'Dismiss',() => send('no'))
  box.scrollIntoView({block:'nearest'})
}
function menu(parent, matches) {
  for (const row of matches || []) {
    restaurants.set(row.restaurant.restaurant_id,row.restaurant.name)
    add(parent,'h3',row.restaurant.name + ' · ★ ' + row.restaurant.rating)
    if (row.matching_dish_count > row.matching_dishes.length) {
      button(parent,'Show full menu',() => send('Show menu ' + row.restaurant.restaurant_id))
    }
    for (const dish of row.matching_dishes) {
      const item = add(parent,'div','','dish')
      thumbnail(item,dish,row.restaurant.cuisine)
      add(item,'b',dish.name + ' · ₹' + dish.price)
      add(item,'small',dish.dish_id + ' · ★ ' + dish.rating + ' · Spice ' + dish.spice_level + '/5 · ' + dish.eta_minutes + ' min')
      add(item,'small',dish.veg_type + (dish.allergens.length ? ' · Contains ' + dish.allergens.join(', ') : ''),'diet ' + dish.veg_type)
      const replace = row.requires_cart_replacement
      button(item,replace ? 'Replace cart' : 'Add',() => {
        if (replace && !confirm('Replace the entire cart with one ' + dish.name + '?')) return
        send((replace ? 'Replace with ' : 'Add ') + dish.dish_id)
      })
    }
  }
}
async function readStream(response, activity) {
  let buffer = ''
  for await (const chunk of response.body.pipeThrough(new TextDecoderStream())) {
    const lines = (buffer + chunk).split('\n')
    buffer = lines.pop()
    for (const line of lines) {
      const event = JSON.parse(line)
      if (event.tool) trace(activity,event.tool)
      if (event.error) throw Object.assign(Error(event.error),{status:event.status})
      if (event.result) return event.result
    }
  }
  throw Error('Incomplete reply')
}
async function send(text, recover = false) {
  if (busy || (!recover && (pending || !snapshot || !text.trim()))) return
  busy = true
  generation++
  if (!recover) {
    pending = {message_id:crypto.randomUUID(),conversation_id:store.conversation,
      reply_to:decision?.reply_id,cart_version:snapshot.cart.version,text}
    store.pending = JSON.stringify(pending)
  }
  clearDecision()
  controls()
  const thread = $('thread')
  panels()
  intro.remove()
  const title = pending.text.slice(0,45)
  add(thread,'div',pending.text,'user')
  const reply = add(thread,'article','')
  const activity = add(reply,'div','Genie','activity working')
  thread.scrollTop = thread.scrollHeight
  const followFrom = thread.scrollTop
  try {
    const response = await api('chat',pending,'POST',true)
    const data = await readStream(response,activity)
    pending = null
    store.removeItem('pending')
    store.conversation = data.conversation_id
    const id = data.conversation_id
    const chat = historyRows.get(id) || {title}
    historyRows.delete(id)
    historyRows.set(id,{...chat,date:new Date().toLocaleDateString()})
    renderHistory()
    const follow = thread.scrollTop >= followFrom - 16
    message(reply,data.message,data.code)
    if (!data.matches?.length && data.matches) add(reply,'small','Try another dish or cuisine.')
    menu(reply,data.matches)
    if (follow) reply.scrollIntoView({block:'nearest'})
    const state = await refresh()
    if (data.approval && state?.approval === data.reply_id) approval(data)
    if (data.order) add(reply,'b','Order ' + data.order.order_id + ' · ' + data.order.status)
  } catch (error) {
    if ([404,409,422].includes(error.status)) {
      pending = null
      store.removeItem('pending')
      store.removeItem('conversation')
      add(reply,'p','Conversation unavailable. Check the latest cart and order before continuing.')
    } else {
      add(reply,'p','Reply interrupted. Recover this message before continuing.')
    }
    await refresh()
  } finally {
    busy = false
    controls()
    activity.classList.remove('working')
  }
}
function resizeInput() {
  input.style.height = 'auto'
  input.style.height = input.scrollHeight + 'px'
  controls()
}
input.oninput = resizeInput
input.onkeydown = event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    $('composer').requestSubmit()
  }
}
$('composer').onsubmit = event => {
  event.preventDefault()
  send(input.value)
  input.value = ''
  resizeInput()
}
$('preview').onclick = () => send('Preview my order')
$('retry').onclick = () => send('',true)
if (!token) {
  $('welcome').hidden = false
  $('welcome').append($('account'))
  account('login')
  $('account').show()
} else {
  $('welcome').hidden = true
  $('workspace').hidden = $('profile').hidden = $('logout').hidden = false
  renderHistory()
  for (const idea of ['Something spicy under ₹300','A royal vegetarian dinner','Find me something sweet','Dinner for two','Something that arrives in 30 minutes']) {
    button($('ideas'),idea,() => send(idea))
  }
  controls()
  await refresh()
  if (pending) await send('',true)
  // A tab switch can fire both visibilitychange and focus.
  function resume() {
    clearTimeout(pollTimer)
    if (!document.hidden) pollTimer = setTimeout(sync, 0)
  }
  window.addEventListener('online',resume)
  window.addEventListener('focus',resume)
  document.addEventListener('visibilitychange',resume)
}


