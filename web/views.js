import {icon} from './icons.js'

export const $ = selector => document.querySelector(selector)
export const all = selector => Array.from(document.querySelectorAll(selector))
export const escapeText = value => String(value).replace(/[&<>"']/g,
  ch => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[ch]))
const tone = label => ({'4':'four', '6':'six', W:'wicket', Wd:'extra', Nb:'extra'}[label] || '')
const empty = text => `<div class="empty">${text}</div>`
const plural = count => `${count} run${count===1?'':'s'}`
const overs = balls => `${Math.floor(balls/6)}.${balls%6}`

export function renderScore(match) {
  const c = match.cards.at(-1)
  const remain = 120-c.legalBalls
  const need = match.target-c.runs
  for (const [i,id] of ['ind','aus'].entries()) {
    const card = match.cards[i]
    const side = $('#'+id)
    side.classList.toggle('batting', card===c && !card.done)
    const score = side.querySelector('.score')
    score.classList.toggle('waiting', !card)
    score.innerHTML = card ? `${card.runs}/${card.wickets}<small>(${card.overs})</small>` : 'Yet to bat'
  }
  $('#situation').textContent = match.result || (match.innings===2
    ? `Australia need ${plural(need)} from ${remain} ball${remain===1?'':'s'}`
    : (c.done ? `Australia need ${match.target} runs to win` : 'India batting first'))
  $('#announce').textContent = `${c.team} ${c.runs} for ${c.wickets} in ${c.overs} overs.`
  const rates = [[match.innings===1?'1st innings':'2nd innings',''], ['CRR',c.runRate.toFixed(2)]]
  if (match.innings===2 && !match.result) rates.push(['RRR',(6*need/remain).toFixed(2)])
  $('#rates').innerHTML = rates.map(([name,value])=>`<span>${name}${value?`<strong>${value}</strong>`:''}</span>`).join('')
  const count = c.thisOver.filter(b=>!['Wd','Nb'].includes(b.label)).length
  $('#dots').innerHTML = c.thisOver.map(b=>`<b class="${tone(b.label)}">${b.label}</b>`).join('')
    + (c.done ? '' : '<b aria-hidden="true" class="pending"></b>'.repeat(6-count))
  $('#dots').scrollLeft = $('#dots').scrollWidth
  $('#overTotal').textContent = plural(c.overRuns)
  document.title = `${c.team} ${c.runs}/${c.wickets} (${c.overs}) · Krikbuzz Live`
}

export function renderFeed(balls, reset=false) {
  const feed = $('#feed')
  const oldTop = feed.scrollTop
  const oldHeight = feed.scrollHeight
  const filter = $('#filter').value
  const deliveries = balls.filter(ball => filter==='All balls' ||
    (filter==='Boundaries' && ball.runs>=4) || (filter==='Wickets' && ball.wicket) ||
    (filter==='Extras' && ball.extra)).reverse()
  feed.innerHTML = deliveries.map(ball => {
    const end = ball.overEnd && filter==='All balls'
      ? `<div class="end"><span>${ball.inningsEnd?'End of innings':'End of over '+ball.over} · ${plural(ball.overRuns)}</span><span>${ball.score.team} ${ball.score.runs}/${ball.score.wickets}</span></div>`
      : ''
    return end + `<article class="row" data-seq="${ball.seq}">
      <time>${ball.display}</time><span class="outcome ${tone(ball.label)}">${ball.label}</span>
      <div><strong>${ball.bowler} <span>to</span> ${ball.batter}</strong><p>${escapeText(ball.commentary)}</p></div></article>`
  }).join('') || empty(filter==='All balls'?'Waiting for the first delivery.':`No ${filter.toLowerCase()} yet.`)
  feed.scrollTop = reset || oldTop<12 ? 0 : oldTop + feed.scrollHeight-oldHeight
}

export function renderCard(match) {
  $('#scorecard').innerHTML = [...match.cards].reverse().map(c => {
    const batters = c.batters.filter((b,i)=>b.balls || c.ends.includes(i))
    const batting = batters.map((b,i)=>`<tr><td>${b.name}${!c.done && c.ends[0]===i?' *':''}
      <small>${b.out?'b '+b.out:'not out'}</small></td><td><b>${b.runs}</b></td>
      <td>${b.balls}</td><td>${b.fours}</td><td>${b.sixes}</td><td>${b.balls?(b.runs*100/b.balls).toFixed(1):'–'}</td></tr>`).join('')
    const bowling = c.bowlers.filter(b=>b.balls || b.runs).map(b=>`<tr><td>${b.name}</td>
      <td>${overs(b.balls)}</td><td>${b.runs}</td><td><b>${b.wickets}</b></td><td>${b.balls?(6*b.runs/b.balls).toFixed(2):'–'}</td></tr>`).join('')
    return `<h3>${c.team} · ${c.runs}/${c.wickets} (${c.overs})</h3>
      <table><thead><tr><th>Batting</th><th>R</th><th>B</th><th>4s</th><th>6s</th><th>SR</th></tr></thead><tbody>${batting}</tbody></table>
      <p>Extras ${c.extras} · Run rate ${c.runRate.toFixed(2)}</p>
      <table><thead><tr><th>Bowling</th><th>O</th><th>R</th><th>W</th><th>Econ</th></tr></thead><tbody>${bowling}</tbody></table>`
  }).join('')
}

export function renderChat(messages, force=false) {
  const box = $('#messages')
  const atBottom = box.scrollHeight-box.scrollTop-box.clientHeight < 55
  box.innerHTML = messages.map(m=>`<div class="bubble"><b>${escapeText(m.name)}</b><small>${new Date(m.timestamp).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})}</small><p>${escapeText(m.text)}</p></div>`).join('') || empty('No messages yet. Start the conversation.')
  if (force || atBottom) box.scrollTop = box.scrollHeight
}

export function renderBoard(board,user) {
  const rows = board.map((item,i)=>`<tr class="${item.userId===user?.id?'mine':''}">
    <td>${i+1}. ${escapeText(item.name)}${item.userId===user?.id?' (you)':''}</td>
    <td>${item.played}</td><td>${item.correct}</td><td><strong>${item.points}</strong></td></tr>`).join('')
  $('#rankings').innerHTML = rows ? `<table><thead><tr><th>Fan</th><th>Scored</th><th>Exact</th><th>Points</th></tr></thead><tbody>${rows}</tbody></table>` : empty('The first prediction will open the leaderboard.')
}

export function renderPicks(picks, user) {
  $('#history').innerHTML = !user ? empty('Sign in to see your picks.<button class="action" id="historyLogin">Sign in</button>') :
    picks.map(p=>`<div class="historyItem"><div><b>Over ${p.over} · ${p.innings===1?'India':'Australia'}</b>
    <br><span>Game ${p.gameId} · Picked ${p.bucket}${p.actual!==null?` · ${plural(p.actual)}`:''}</span></div>
    <strong>${p.void?'Voided':p.points===null?'Pending':`+${p.points} pts`}</strong></div>`).join('') || empty('Choose a runs bucket to make your first prediction.')
}

export function renderSummary(summary) {
  $('#recap').hidden = !summary
  if (!summary) return
  $('#recap').innerHTML = `<h2>${icon('sparkles')}Innings recap</h2>
    <p>Game ${summary.gameId} · ${summary.innings===1?'India':'Australia'} · ${summary.source==='model'?'AI picks':'Highlights'}</p>
    <ul>${summary.highlights.map(text=>`<li>${escapeText(text)}</li>`).join('')}</ul>`
}
