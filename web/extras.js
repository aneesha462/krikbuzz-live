import {$} from './views.js'

let pushKey, registration, installPrompt
export function setPushKey(value) {pushKey=value}

function preference(enabled) {
  $('#bell').setAttribute('aria-pressed',enabled)
  try { localStorage.setItem('wickets',enabled?'yes':'no') } catch {}
}

export function wicketNotice(ball) {
  if (pushKey || $('#bell').getAttribute('aria-pressed')!=='true') return
  registration?.showNotification(`Wicket! ${ball.score.team} ${ball.score.runs}/${ball.score.wickets}`,{
    body:`${ball.bowler} bowls ${ball.batter}.`,icon:'/icon192.png',tag:'wicket'
  }).catch(()=>preference(false))
}

export async function enableExtras({ask,dialog,api}) {
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition
  $('#mic').hidden=!Speech
  $('#mic').onclick=()=>{
    const recognition=new Speech()
    recognition.lang='en-IN'
    $('#mic').classList.add('listening')
    $('#answer').textContent='Listening…'
    recognition.onresult=e=>{
      const text=e.results[0][0].transcript
      $('#question').value=text
      ask(text)
    }
    recognition.onerror=()=>$('#answer').textContent='Voice input unavailable. Type your question below.'
    recognition.onend=()=>$('#mic').classList.remove('listening')
    recognition.start()
  }
  window.addEventListener('beforeinstallprompt',event=>{
    event.preventDefault()
    installPrompt=event
    $('#install').hidden=false
  })
  $('#install').onclick=async()=>{
    await installPrompt.prompt()
    $('#install').hidden=true
  }
  $('#bell').onclick=()=>{
    if (!('Notification' in window) || !registration) {
      return dialog('Wicket alerts','<p>This browser needs notification support and a secure connection. Try opening the app directly in a new tab.</p>')
    }
    const active=$('#bell').getAttribute('aria-pressed')==='true'
    const mode=pushKey?'Get a push notification even when the page is closed.':'Get notifications while this match is open. Background push is off on this server.'
    dialog('Wicket alerts',`<p>${mode}</p><button id="toggle" class="action">${active?'Turn alerts off':'Enable alerts'}</button>`)
    $('#toggle').onclick=async()=>{
      try {
        if (!active && await Notification.requestPermission()!=='granted') {
          return dialog('Alerts blocked','<p>Allow notifications in your browser’s site settings to turn on alerts.</p>')
        }
        if (pushKey) {
          if (!registration.pushManager) throw new Error('Web Push unavailable')
          if (active) {
            const sub=await registration.pushManager.getSubscription()
            if (sub) {
              await api('subscription',sub.toJSON(),'DELETE')
              await sub.unsubscribe()
            }
          } else {
            const sub=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:pushKey})
            await api('subscription',sub.toJSON())
          }
        }
        preference(!active)
        $('#dialog').close()
      } catch {
        dialog('Couldn’t update alerts','<p>Check notification permissions and browser support, then try again.</p>')
      }
    }
  }
  if ('serviceWorker' in navigator) {
    try {
      await navigator.serviceWorker.register('/sw.js')
      registration=await navigator.serviceWorker.ready
      preference(localStorage.getItem('wickets')==='yes' && Notification.permission==='granted')
    } catch { /* offline caching and notifications are optional */ }
  }
}
