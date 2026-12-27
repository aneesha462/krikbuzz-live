import {$, all, escapeText, renderScore, renderFeed, renderCard, renderChat,
  renderBoard, renderPicks, renderSummary} from './views.js'
import {enableExtras, setPushKey, wicketNotice} from './extras.js'

const base = '/api/matches/demo/'
let user, token, match, socket, reconnectTimer, cursor = 0, delay = 600
let balls = [], messages = [], picks = [], board = []
let tab = 'feed', bucket, targetKey, connected = false, locking = false
let signup = false

function read(key) {
  try {return JSON.parse(localStorage.getItem(key))} catch {return null}
}
function save(key, value) {
  try {localStorage.setItem(key, JSON.stringify(value))} catch { /* still works in memory */ }
}
async function api(path,data,method) {
  const response = await fetch(path.startsWith('/') ? path : base+path, {
    method:method || (data?'POST':'GET'),
    headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},
    body:data?JSON.stringify(data):undefined, signal:AbortSignal.timeout(10000)
  })
  const result = await response.json()
  if (!response.ok) {
    if (response.status===401 && !path.startsWith('/api/auth/')) session(null)
    throw new Error(result.error || 'Something went wrong. Please try again.')
  }
  return result
}
function setStatus(live, message='') {
  connected = live
  $('#live span').textContent = live?'Live':navigator.onLine?'Connecting':'Offline'
  $('#live').classList.toggle('on',live)
  $('#notice').hidden = !message
  $('#notice').textContent = message
  renderPrediction()
}
function draw(reset=false) {
  if (!match) return
  renderScore(match)
  if (tab==='feed') renderFeed(balls,reset)
  if (tab==='scorecard') renderCard(match)
  renderPrediction()
  save('scorecard',{match,balls:balls.slice(-60)})
}
function showSnapshot(data) {
  if (match && data.match.seq < cursor) return
  match = data.match
  cursor = match.seq
  balls = data.balls
  board = data.leaderboard
  messages = data.chat
  setPushKey(data.pushKey)
  $('#aiTag').textContent = data.ai?'AI':'Stats'
  if (data.ai && !$('#privacy')) {
    const note = document.createElement('p')
    note.id='privacy'
    note.className='hint'
    note.textContent='Chat and questions are processed by an AI provider. Keep personal information private.'
    $('#chatForm').append(note)
  }
  renderSummary(data.summary)
  renderBoard(board,user)
  renderChat(messages)
  draw()
}
async function refresh() {
  const data = await api('snapshot')
  showSnapshot(data)
  await myPicks()
}

function receive(event) {
  const msg = JSON.parse(event.data)
  switch(msg.type) {
    case 'ball':
      if (msg.seq<=cursor) return
      if (msg.seq!==cursor+1) return socket.close()
      cursor = msg.seq
      if (balls.at(-1)?.gameId!==msg.gameId) balls = []
      const {match:state,...ball} = msg
      balls.push(ball)
      if (state) {
        match = state
        draw()
        if (ball.wicket && connected) wicketNotice(ball)
        if (ball.overEnd) myPicks()
      }
      break
    case 'ready':
      delay = 600
      setStatus(true)
      // Reconcile chat, scorecard and any late AI patches after ordered ball replay.
      refresh().catch(()=>socket?.close())
      break
    case 'commentary': {
      const ball = balls.find(b=>b.seq===msg.seq)
      if (ball) {
        ball.commentary = msg.commentary
        const line = $(`[data-seq="${msg.seq}"] p`)
        if (line) line.textContent = msg.commentary
      }
      break
    }
    case 'chat':
      addMessage(msg)
      break
    case 'leaderboard':
      board = msg.leaderboard
      renderBoard(board,user)
      break
    case 'summary':
      renderSummary({...msg.summary,gameId:msg.gameId,innings:msg.innings})
  }
}

function retry() {
  clearTimeout(reconnectTimer)
  const stamp = match?.lastAt ? ' Showing the last score from '+new Date(match.lastAt).toLocaleTimeString()+'.' : ''
  setStatus(false, (navigator.onLine?'Reconnecting to the match…':'You’re offline.')+stamp)
  reconnectTimer = setTimeout(connect,delay)
  delay = Math.min(delay*2,8000)
}

async function connect() {
  clearTimeout(reconnectTimer)
  if (socket && socket.readyState<2) return
  try {
    if (!match) await refresh()
    const protocol = location.protocol==='https:'?'wss':'ws'
    const ws = new WebSocket(`${protocol}://${location.host}/ws?matchId=demo&since=${cursor}&view=1`)
    socket = ws
    ws.onmessage = e => {if (socket===ws) receive(e)}
    ws.onclose = event => {
      if (ws!==socket) return
      if (event.code===1008) { match=null; cursor=0 }
      retry()
    }
    ws.onerror = ()=>ws.close()
  } catch {retry()}
}
window.addEventListener('online',connect)
window.addEventListener('offline',()=>{socket?.close();retry()})
document.addEventListener('visibilitychange',()=>{
  if (!document.hidden && (!socket || socket.readyState>=2)) connect()
})

function route() {
  const page = ['predictions','leaderboard'].includes(location.hash.slice(1))?location.hash.slice(1):'match'
  for (const a of all('nav a')) {
    const current = a.dataset.page===page
    $('#'+a.dataset.page).hidden = !current
    if (current) a.setAttribute('aria-current','page')
    else a.removeAttribute('aria-current')
  }
  $('.columns').classList.toggle('onPredictions',page==='predictions')
  if (page==='predictions') myPicks()
  window.scrollTo(0,0)
}
window.addEventListener('hashchange',route)
for (const link of all('nav a,.brand')) link.onclick = event => {
  event.preventDefault()
  history.pushState(null,'',link.hash)
  route()
}
$('#back').onclick = ()=>window.scrollTo(0,0)
all('[data-tab]').forEach(button=>button.onclick=()=>{
  tab=button.dataset.tab
  for (const b of all('[data-tab]')) {
    const active=b.dataset.tab===tab
    b.classList.toggle('active',active)
    b.setAttribute('aria-pressed',active)
    $('#'+b.dataset.tab).hidden=!active
  }
  $('.filter').hidden=tab!=='feed'
  if (tab==='chat') {
    $('#unread').hidden=true
    renderChat(messages,true)
  }
  draw(true)
})
$('#filter').onchange = ()=>renderFeed(balls,true)

// Every account operation checks the server session. Local storage is only a convenience.
function session(value) {
  token = value?.token
  user = value?.user
  save('session',value)
  $('#signin span').textContent = user?.name || 'Sign in'
  picks = []
  renderBoard(board,user)
  renderPrediction()
  if (token) myPicks()
}
function dialog(title,detail='') {
  $('#title').textContent=title
  $('#detail').innerHTML=detail
  $('#auth').hidden=true
  if (!$('#dialog').open) $('#dialog').showModal()
}
$('.close').onclick = ()=>$('#dialog').close()
function authForm(create=false) {
  signup=create
  const title = signup?'Create account':'Sign in'
  dialog(title,'<p>Make predictions and join the fan chat.</p>')
  $('#auth').hidden=false
  $('#nameLabel').hidden=!signup
  $('#name').required=signup
  $('#password').autocomplete=signup?'new-password':'current-password'
  $('#authError').textContent=''
  $('#submitAuth').textContent=title
  $('#swap').textContent=signup?'Already a fan? Sign in':'New here? Create account'
  $(signup?'#name':'#email').focus()
}
$('#swap').onclick = ()=>authForm(!signup)
$('#signin').onclick = ()=>{
  if (!user) return authForm()
  dialog('Your account',`<p>${escapeText(user.name)} · ${escapeText(user.role)}<br>${escapeText(user.email)}</p><button class="action" id="logout">Sign out</button>`)
  $('#logout').onclick = async()=>{
    try {await api('/api/auth/logout',{})} catch { /* clear offline session as well */ }
    session(null)
    $('#dialog').close()
  }
}
$('#auth').onsubmit = async event=>{
  event.preventDefault()
  $('#submitAuth').disabled=true
  try {
    const data = {email:$('#email').value,password:$('#password').value}
    if (signup) data.name=$('#name').value
    session(await api('/api/auth/'+(signup?'signup':'login'),data))
    $('#auth').reset()
    $('#dialog').close()
  } catch (err) {$('#authError').textContent=err.message}
  finally {$('#submitAuth').disabled=false}
}

const key = p=>`${p.gameId}/${p.innings}/${p.over}`
function pickStatus(text) {
  $('#pickStatus').textContent=text
  $('#pickStatus').hidden=!text
}
function renderPrediction() {
  renderPicks(picks,user)
  if ($('#historyLogin')) $('#historyLogin').onclick=()=>authForm()
  const target=match?.nextPrediction
  if (!target) return
  if (targetKey!==key(target)) {
    targetKey=key(target)
    bucket=null
    pickStatus('')
  }
  const existing=picks.find(p=>key(p)===targetKey)
  const name=target.innings===1?'India':'Australia'
  $('#prompt').innerHTML=`How many runs in <b>over ${target.over}</b>?${target.over===1?' · '+name:''}`
  all('[data-value]').forEach(b=>{
    b.disabled=!!existing || locking || !connected
    b.setAttribute('aria-pressed',b.dataset.value===(existing?.bucket || bucket))
  })
  $('#lock').disabled=!!existing || locking || !connected
  $('#lock').classList.toggle('locked',!!existing)
  $('#lock span').textContent=existing?'Prediction locked':locking?'Locking…':'Lock prediction'
}
async function myPicks() {
  if (!token) return
  const requested=token
  try {
    const data=await api('predictions')
    if (requested!==token) return
    picks=data.predictions
    user=data.user
    renderPrediction()
  } catch(err) {pickStatus(err.message)}
}
all('[data-value]').forEach(b=>b.onclick=()=>{
  bucket=b.dataset.value
  pickStatus('')
  renderPrediction()
})
$('#lock').onclick = async()=>{
  if (!user) return authForm()
  if (!bucket) return pickStatus('Choose a runs bucket first.')
  locking=true
  const prediction={...match.nextPrediction,bucket}
  renderPrediction()
  try {
    const data=await api('predictions',prediction)
    picks.unshift(data.prediction)
    pickStatus('')
  } catch (err) {
    pickStatus(err.message)
    await myPicks()
  } finally { locking=false; renderPrediction() }
}
$('#info').onclick=()=>dialog('How predictions work',`<p>Pick the total runs in the next over, including extras. The first delivery locks that over, even a wide.</p><p>Earn 10 points for an exact pick, 3 for the adjacent bucket and 0 otherwise. A shortened final over counts. If the innings ends before your over starts, your pick is void.</p>`)

function addMessage(msg) {
  if (messages.some(m=>m.id===msg.id)) return
  messages=[...messages,msg].sort((a,b)=>a.id-b.id).slice(-60)
  if (tab!=='chat') $('#unread').hidden=false
  renderChat(messages,msg.userId===user?.id)
}
$('#chatForm').onsubmit=async event=>{
  event.preventDefault()
  if (!user) return authForm()
  const text=$('#message').value.trim()
  if (!text) return
  $('#chatForm button').disabled=true
  $('#chatStatus').textContent='Checking message…'
  try {
    addMessage(await api('chat',{text}))
    $('#message').value=''
    $('#chatStatus').textContent='Sent · Up to 5 messages every 10 seconds.'
  } catch(err){$('#chatStatus').textContent=err.message}
  finally {$('#chatForm button').disabled=false}
}
async function ask(question) {
  if (!question || $('#askForm .send').disabled) return
  $('#answer').textContent='Checking the scorecard…'
  $('#askForm .send').disabled=true
  try {
    const data=await api('ask',{question})
    $('#answer').innerHTML=`<small>${escapeText(question)} · Ball #${data.seq}</small>${escapeText(data.answer)}`
    $('#question').value=''
  } catch(err){ $('#answer').textContent=err.message }
  finally {$('#askForm .send').disabled=false}
}
$('#askForm').onsubmit=event=>{event.preventDefault();ask($('#question').value.trim())}
all('.questions button').forEach(b=>b.onclick=()=>ask(b.textContent))

enableExtras({ask,dialog,api})
session(read('session'))
route()
const cached=read('scorecard')
if (cached?.match) {
  match=cached.match
  balls=cached.balls
  cursor=match.seq
  draw()
  setStatus(false,'Showing the saved score while reconnecting…')
}
connect()
