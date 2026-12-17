import {test,expect} from '@playwright/test';
for (const width of [360, 1280]) {
 test(`chat controls stay inside the dialog at ${width}px`, async ({page}) => {
   await page.setViewportSize({width,height:720});
   await page.emulateMedia({reducedMotion:'reduce'});
   await page.goto('./');
   await page.locator('#chat-launcher').getByText('Chat with Nihad').click();
   const dialog = page.getByRole('dialog',{name:'Chat with Nihad'});
   await expect(dialog).toBeVisible();
   const panel = await dialog.boundingBox();
   expect(panel!.x + panel!.width).toBeCloseTo(width);
   expect(panel!.y).toBe(0);
   if (width > 520) expect(panel!.x).toBeGreaterThan(width / 2);
   await dialog.evaluate(el=>el.removeAttribute('data-api'));
   await page.getByLabel('Your question').fill('list all repositories');
   await page.getByLabel('Your question').press('Enter');
   await expect(page.locator('#starters')).toBeHidden();
   await expect(page.locator('.turn .citations a')).toHaveCount(14);
   const layout = await dialog.evaluate(el=>{
     const form = el.querySelector('form')!.getBoundingClientRect();
     const log = el.querySelector('#messages')!.getBoundingClientRect();
     return form.top >= log.bottom && form.bottom <= innerHeight && el.scrollWidth <= el.clientWidth;
   });
   expect(layout).toBe(true);
   await page.getByRole('button',{name:'Start a new conversation'}).click();
   await expect(page.locator('#starters')).toBeVisible();
 });
}
test('mobile project chat moves keyboard focus to cited evidence',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.emulateMedia({reducedMotion:'reduce'});
 await page.route('**/api/chat/stream',async route=>{
   expect(route.request().postDataJSON().project).toBe('repo-vk-automobiles');
   await route.fulfill({json:{answer:'SQLite.',sources:[{id:'repo-vk-automobiles',title:'VK AutoMobiles evidence'}],request_id:'1'.repeat(32)}});
 });
 await page.route('**/api/timing',r=>r.fulfill({json:{ok:true}}));
 await page.goto('./');
 await page.locator('#chat').evaluate(el=>el.setAttribute('data-api',location.origin));
 const trigger=page.locator('#repo-vk-automobiles button');
 await trigger.click();
 await page.getByLabel('Your question').fill('Which tools?');
 await page.getByRole('button',{name:'Send question'}).click();
 await expect(page.getByText('SQLite.',{exact:true})).toBeVisible();
 await page.getByText('VK AutoMobiles evidence').click();
 await expect(page.locator('dialog')).not.toBeVisible();
 await expect(page.locator('#repo-vk-automobiles')).toBeFocused();
});
test('failed inference leaves portfolio evidence accessible',async({page})=>{
 await page.route('**/api/chat/stream',r=>r.fulfill({status:503,json:{request_id:'a'.repeat(32)}}));
 await page.goto('./');
 await page.locator('#chat').evaluate(el=>el.setAttribute('data-api',location.origin));
 await page.locator('#chat-launcher').click();
 await page.getByLabel('Your question').fill('Projects?');
 await page.getByRole('button',{name:'Send question'}).click();
 await expect(page.getByRole('status')).toContainText('Reference');
 await page.keyboard.press('Escape');
 await expect(page.locator('dialog')).not.toBeVisible();
});
test('static deployment answers with clearly labelled source excerpts',async({page})=>{
 await page.goto('./');
 await page.locator('#chat').evaluate(el=>el.removeAttribute('data-api'));
 await page.locator('#chat-launcher').click();
 await page.getByLabel('Your question').fill('Bootstrap');
 await page.getByRole('button',{name:'Send question'}).click();
 await expect(page.getByRole('status')).toContainText('Showing matching excerpts');
 await expect(page.locator('#messages a').first()).toBeVisible();
});



test('greeting answers immediately and preserves context for a factual question',async({page})=>{
 let requests=0;
 await page.route('**/api/chat/stream',async route=>{
   requests++;
   expect(route.request().postDataJSON().history).toEqual([
     {role:'user',content:'hi'},
     {role:'assistant',content:"Hi! What would you like to know about Nihad's projects, skills, or experience?"}
   ]);
   await route.fulfill({json:{answer:'VK AutoMobiles uses SQLite.',sources:[{id:'repo-vk-automobiles',title:'VK AutoMobiles'}],request_id:'2'.repeat(32)}});
 });
 await page.route('**/api/timing',route=>route.fulfill({json:{ok:true}}));
 await page.goto('./');
 await page.locator('#chat').evaluate(el=>el.setAttribute('data-api',location.origin));
 await page.locator('#chat-launcher').click();
 await page.getByLabel('Your question').fill('hi');
 await page.getByRole('button',{name:'Send question'}).click();
 await expect(page.getByText("Hi! What would you like to know about Nihad's projects, skills, or experience?",{exact:true})).toBeVisible();
 expect(requests).toBe(0);
 await expect(page.locator('#starters')).toBeVisible();
 await page.getByLabel('Your question').fill('Which database does VK AutoMobiles use?');
 await page.getByRole('button',{name:'Send question'}).click();
 await expect(page.getByText('VK AutoMobiles uses SQLite.',{exact:true})).toBeVisible();
 expect(requests).toBe(1);
 await expect(page.locator('.turn .citations a')).toHaveCount(1);
});

test('offline greeting gives a conversational reply',async({page})=>{
 await page.goto('./');
 await page.locator('#chat').evaluate(el=>el.removeAttribute('data-api'));
 await page.locator('#chat-launcher').click();
 await page.getByLabel('Your question').fill('Hello!');
 await page.getByRole('button',{name:'Send question'}).click();
 await expect(page.getByText("Hi! What would you like to know about Nihad's projects, skills, or experience?",{exact:true})).toBeVisible();
 await expect(page.locator('#status')).toBeEmpty();
});

test('streamed detail renders as a list with validated links', async ({page}) => {
  const events = [
    ['start',{request_id:'a'.repeat(32)}],
    ['status',{phase:'retrieving'}],
    ['delta',{text:'## Deployment\n- Docker'}],
    ['delta',{text:' on Render\n- PostgreSQL on Supabase'}],
    ['done',{answer:'## Deployment\n- Docker on Render\n- PostgreSQL on Supabase\n\n<script>unsafe</script>',
             request_id:'a'.repeat(32), sources:[{id:'portfolio-agent',title:'Assistant project'}]}],
  ];
  await page.route('**/api/chat/stream', route => route.fulfill({
    contentType:'text/event-stream',
    body:events.map(([event,data])=> 'event: '+event+'\ndata: '+JSON.stringify(data)+'\n\n').join(''),
  }));
  await page.route('**/api/timing', route=>route.fulfill({json:{ok:true}}));
  await page.goto('./');
  await page.locator('#chat').evaluate(el=>el.setAttribute('data-api',location.origin));
  await page.locator('#chat-launcher').click();
  await page.getByLabel('Your question').fill('How is this hosted?');
  await page.getByRole('button',{name:'Send question'}).click();
  await expect(page.locator('#messages').getByRole('heading',{name:'Deployment',exact:true})).toBeVisible();
  await expect(page.locator('#messages .assistant li')).toHaveCount(2);
  await expect(page.locator('#messages .assistant script')).toHaveCount(0);
  await expect(page.getByRole('link',{name:'Assistant project'})).toBeVisible();
});

test('architecture controls work with reduced motion and link to a case study', async ({page}) => {
  await page.setViewportSize({width:360,height:740});
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.goto('./');
  const architecture = page.locator('[data-architecture]');
  await expect(architecture.locator('canvas')).toBeHidden();
  const evidence = architecture.getByRole('button',{name:'Evidence'});
  await evidence.focus();
  await page.keyboard.press('Enter');
  await expect(evidence).toHaveAttribute('aria-pressed','true');
  await expect(architecture.getByText(/PostgreSQL and pgvector/)).toBeVisible();
  await page.locator('#portfolio-agent').getByRole('link',{name:'Case study'}).click();
  await expect(page.getByRole('heading',{name:'How I hosted it'})).toBeVisible();
});
