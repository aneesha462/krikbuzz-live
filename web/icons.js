const paths = {
  activity:'M2 12h5l3-9 4 18 3-9h5',
  target:'M20 12a8 8 0 1 1-8-8m4 8a4 4 0 1 1-4-4m0 4 8-8m-3 3v-3l3-2v3h3l-3 3h-3',
  trophy:'M7 3h10v6a5 5 0 0 1-10 0Zm0 2H3v2a5 5 0 0 0 5 5m9-7h4v2a5 5 0 0 1-5 5m-4 2v6m-5 1h10',
  user:'M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21a8 7 0 0 1 16 0',
  bell:'M6 9a6 6 0 1 1 12 0c0 7 3 7 3 9H3c0-2 3-2 3-9m4 12q2 2 4 0',
  radio:'M8 8a6 6 0 0 0 0 8m8 0a6 6 0 0 0 0-8M5 5a10 10 0 0 0 0 14m14 0a10 10 0 0 0 0-14M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0Z',
  chart:'M4 20v-8m5 8V4m6 16V9m5 11H2',
  chat:'M21 11a9 8.5 0 0 1-12 8L3 21l1.4-5.5A9 8.5 0 1 1 21 11ZM8 10h8m-8 4h5',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 11v5m0-9v.5',
  lock:'M6 10h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2Zm2 0V7a4 4 0 0 1 8 0v3m-4 5v2',
  sparkles:'M10 4Q11 12 18 13Q11 14 10 22Q9 14 2 13Q9 12 10 4ZM19 2v6m-3-3h6M3 3v3M1.5 4.5h3',
  mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0ZM5 11a7 7 0 0 0 14 0m-7 7v4m-3 0h6',
  send:'M3 10 21 3l-7 18-3-8-8-3Zm8 3L21 3',
  down:'m6 9 6 6 6-6',
  x:'M6 6l12 12M6 18 18 6',
  bat:'M3 16 13 6l5 5L8 21 3 16Zm13-8 5-5m-2 0 2 2M6 15l3 3M16 19a2 2 0 1 0 4 0 2 2 0 1 0-4 0Z'
}
export function icon(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`
}
document.querySelectorAll('[data-icon]').forEach(el => el.outerHTML = icon(el.dataset.icon))
