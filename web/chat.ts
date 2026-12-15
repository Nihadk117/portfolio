import catalog from '../content/profile.json';
import conversation from '../content/conversation.json';
import projectViews from '../content/project-views.json';
import listPatterns from '../content/project-list-intent.json';

const dialog = document.querySelector<HTMLDialogElement>('#chat')!;
const field = dialog.querySelector('textarea')!;
const form = dialog.querySelector('form')!;
const status = dialog.querySelector<HTMLElement>('#status')!;
const messages = dialog.querySelector<HTMLElement>('#messages')!;
const starters = dialog.querySelector<HTMLElement>('#starters')!;
const history: {role:string,content:string}[] = [];
const session_id = crypto.randomUUID().replaceAll('-', '');
let project = '';
let abort: AbortController | undefined;
function reset() {
  abort?.abort();
  abort = undefined;
  form.querySelector('button')!.disabled = false;
  history.length = 0;
  messages.replaceChildren();
  starters.hidden = false;
  field.value = '';
  status.textContent = '';
}
document.querySelectorAll<HTMLButtonElement>('[data-ask]').forEach(button => button.onclick = () => {
  const nextProject = button.dataset.ask || '';
  if (project !== nextProject) reset();
  project = nextProject;
  if (!messages.childElementCount) line("Hi, I’m Nihad’s portfolio assistant. What would you like to know about his work?");
  dialog.querySelector('#context')!.textContent = project ? 'AI assistant · ' + document.getElementById(project)?.querySelector('h3')?.textContent : 'Nihad’s AI portfolio assistant';
  dialog.showModal();
  field.focus();
});
dialog.querySelector<HTMLButtonElement>('#close')!.onclick = () => dialog.close();
dialog.querySelector<HTMLButtonElement>('#new-chat')!.onclick = () => {
  reset();
  line("What would you like to explore?");
  field.focus();
};
dialog.querySelector<HTMLAnchorElement>('#fallback')!.onclick = () => dialog.close();
field.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});
dialog.querySelectorAll<HTMLButtonElement>('#starters button').forEach(button => button.onclick = () => {
  field.value = button.textContent || '';
  form.requestSubmit();
});
if (new URLSearchParams(location.search).get('chat') === 'open') {
  document.getElementById('chat-launcher')?.click();
}
function line(text:string, role='assistant') {
  const turn = document.createElement('div');
  turn.className = role === 'user' ? 'turn outgoing' : 'turn';
  const p = document.createElement('p');
  p.className = role;
  p.setAttribute('aria-label',role === 'user' ? 'Your message' : 'Assistant message');
  p.textContent = text;
  turn.append(p);
  messages.append(turn);
  messages.scrollTop = messages.scrollHeight;
}
function cite(source:{id:string,title:string,url?:string,repoUrl?:string}) {
  const target = document.getElementById(source.id);
  const a = document.createElement('a');
  const turn = messages.lastElementChild;
  if (!turn) return;
  function attach() {
    let links = turn!.querySelector('.citations');
    if (!links) {
      links = document.createElement('div');
      links.className = 'citations';
      turn!.append(links);
    }
    links.append(a);
  }
  if (!target) {
    const url = source.url || source.repoUrl;
    if (!url || !(url.startsWith('https://github.com/Nihadk117/') ||
        url === 'https://www.linkedin.com/in/nihad117/')) return;
    a.href = url;
    a.textContent = source.title;
    a.target = '_blank';
    a.rel = 'noopener noreferrer';
    attach();
    return;
  }
  a.href = '#'+encodeURIComponent(source.id);
  a.textContent = source.title;
  a.onclick = event => {
    event.preventDefault();
    dialog.close();
    location.hash = encodeURIComponent(source.id);
    target.tabIndex = -1;
    target.focus();
  };
  attach();
}
function localEvidence(question:string) {
  const repeatList = /^(?:please )?(?:share|show|give|send)(?: me)? (?:the|that|this) list(?: again)?(?: please)?[.!?]*$/i.test(question.trim());
  const previous = [...history].reverse().find(turn=>turn.role==='user');
  const subject = repeatList && previous ? previous.content : question;
  const normalized = subject.toLowerCase().replaceAll('’', "'").trim().replace(/\s+/g,' ').replace(/[ ?!.]+$/,'').replace(' don by ',' done by ');
  history.push({role:'user',content:subject});
  const featured = new RegExp(projectViews.featuredPattern).test(normalized);
  const mentionsRepo = catalog.some(row => row.repo && row.repo !== 'portfolio' &&
    [row.repo, row.title].some(name => normalized.includes(name.toLowerCase())));
  const contributions = !mentionsRepo && new RegExp(projectViews.contributionPattern).test(normalized);
  if (featured || contributions) {
    const ids = featured ? projectViews.featured : Object.keys(projectViews.contributions);
    const rows = ids.map(id => catalog.find(row => row.id === id)!);
    const details: Record<string,string> = projectViews.contributions;
    line((featured ? 'Featured projects' : 'Documented contributions') + '\n' +
      rows.map(row => '- ' + (featured ? row.title : details[row.id])).join('\n'));
    rows.forEach(cite);
    return rows.length;
  }
  if (listPatterns.some(pattern => new RegExp(pattern).test(normalized))) {
    const repos = catalog.filter(row => row.repo).sort((a,b) => a.repo!.localeCompare(b.repo!));
    line(`Nihad has ${repos.length} public GitHub repositories:\n` +
      repos.map(row => '• ' + row.repo + (row.fork ? ' (fork)' : '')).join('\n'));
    repos.forEach(cite);
    return repos.length;
  }
  const words = new Set(question.toLowerCase().match(/[a-z0-9+#]+/g) || []);
  for (const word of ['who','what','which','was','are','for','with','the','this','does','how','and','his','did','use','has']) words.delete(word);
  const matches = catalog.map(source => {
    const terms = new Set((source.title+' '+source.text).toLowerCase().match(/[a-z0-9+#]+/g));
    const overlap = [...words].filter(word=>terms.has(word)).length;
    return {source,score:overlap+(source.id===project?2:0)};
  }).filter(result=>result.score>0).sort((a,b)=>b.score-a.score).slice(0,2);
  for (const {source} of matches) {
    line(source.text);
    cite(source);
  }
  return matches.length;
}
form.onsubmit = async event => {
  event.preventDefault();
  const question = field.value.trim();
  if (!question || abort) return;
  const reply = conversation.find(item => new RegExp(item.pattern, 'i').test(question));
  if (reply) {
    line(question, 'user');
    line(reply.answer);
    history.push({role:'user',content:question},{role:'assistant',content:reply.answer});
    field.value = '';
    status.textContent = '';
    field.focus();
    return;
  }
  starters.hidden = true;
  const base = dialog.dataset.api?.replace(/\/$/, '');
  if (!base) {
    line(question,'user');
    field.value = '';
    status.textContent = localEvidence(question)
      ? 'Live AI is offline. Showing matching excerpts from the portfolio.'
      : 'Live AI is offline. Browse the project evidence below or email Nihad.';
    return;
  }
  const controller = new AbortController();
  abort = controller;
  const start = performance.now();
  const timer = window.setTimeout(() => controller.abort(), 180000);
  form.querySelector('button')!.disabled = true;
  line(question,'user');
  field.value = '';
  status.textContent = 'Finding evidence… The service may be waking up.';
  try {
    const response = await fetch(base+'/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},signal:controller.signal,body:JSON.stringify({question,project,session_id,history:history.slice(-4)})});
    const data = await response.json();
    if (controller !== abort) return;
    if (!response.ok) throw new Error(data.request_id || '');
    line(data.answer);
    for (const source of data.sources) {
      cite(source);
    }
    history.push({role:'user',content:question},{role:'assistant',content:data.answer.slice(0,1200)});
    status.textContent = data.model ? 'Answered with ' + data.model : '';
    void fetch(base+'/api/timing',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({request_id:data.request_id,elapsed_ms:Math.round(performance.now()-start)})}).catch(()=>{});
  } catch (error) {
    if (controller === abort) {
      const matched = localEvidence(question);
      status.textContent = (matched ? 'Live AI is unavailable. Showing matching portfolio excerpts.' : 'Chat is temporarily unavailable. Browse project evidence below.') + (error instanceof Error && /^[0-9a-f]{32}$/.test(error.message)? ' Reference '+error.message:'');
    }
  } finally {
    clearTimeout(timer);
    if (controller === abort) {abort = undefined;form.querySelector('button')!.disabled = false;field.focus();}
  }
};
