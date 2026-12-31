// Run against the published, observed batch. No simulated responses or user browser profile.
import assert from 'node:assert/strict'
import { mkdir, readFile } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright-core'

const base = process.env.ATLAS_BASE || 'http://127.0.0.1:8765'
const screens = process.argv.includes('--screens')
const out = fileURLToPath(new URL('../../outputs/atlas/qa/',import.meta.url))
const options = process.argv.find(v=>v.startsWith('--widths='))?.slice(9).split(',').map(Number)
const exe = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  '/usr/bin/chromium', '/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
].find(existsSync)
const deviceSizes = [[390,844],[1280,720],[1024,768],[768,1024],[320,680],[1920,1080],[1440,900],[844,390]]
const problems = []
if (screens) await mkdir(out,{recursive:true})
const browser = await chromium.launch({executablePath:exe,headless:true,args:[
  '--disable-gpu','--disable-background-networking','--no-first-run','--disable-extensions',
  '--disable-sync','--renderer-process-limit=2',
]})
async function pageFor(width,height,motion='reduce',deviceScaleFactor=1) {
  const p = await browser.newPage({viewport:{width,height},locale:'zh-CN',reducedMotion:motion,
    deviceScaleFactor,hasTouch:width<=844,acceptDownloads:true})
  p.on('pageerror',e=>problems.push(width+': '+e.message))
  p.on('console',e=>{ if (e.type()==='error') problems.push(width+': '+e.text().slice(0,180)) })
  p.on('response',r=>{ if (r.status()>=400) problems.push(width+': '+r.status()+' '+r.url()) })
  p.setDefaultTimeout(6500)
  return p
}
async function visit(p,url) {
  await p.goto(new URL(url,base).href,{waitUntil:'networkidle'})
  await p.locator('#intro').waitFor()
  await p.evaluate(()=>document.fonts.ready)
  await frame(p)
}
async function frame(p) {
  await p.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))))
}
const button = (p,name) => p.getByRole('button',{name,exact:true}).first()
const press = (p,name) => button(p,name).click()
const top = (p,selector) => p.locator(selector).first().evaluate(el=>el.scrollIntoView({behavior:'instant',block:'start'}))
async function snap(p,selector,tag) {
  if (selector) await top(p,selector)
  await frame(p)
  const [w,sw] = await p.evaluate(()=>[window.innerWidth,document.documentElement.scrollWidth])
  if (sw>w+1) problems.push(w+' '+tag+' - document overflows by '+(sw-w)+' px')
  if (!screens) return
  await p.evaluate(async()=>{ await Promise.all(Array.from(document.images)
    .filter(im=>im.getBoundingClientRect().top<innerHeight&&im.getBoundingClientRect().bottom>0&&im.clientWidth>0)
    .map(im=>im.decode())) })
  await p.screenshot({path:out+w+'-'+tag+'.png'})
}
async function layouts(width,height) {
  const p = await pageFor(width,height)
  try {
    await visit(p,'/')
    const shot = (selector,name)=>snap(p,selector,name)
    await shot('#intro','intro')
    await shot('#geography','landsat')
    await shot('.scene-dock','dock')
    await shot('#surface','surface')
    await shot('#distribution','joint')
    await shot('#change','change')
    await shot('.board','euler')
    await press(p,'土地流向')
    await shot('.board','flow')
    await press(p,'转移矩阵')
    await shot('.board','transfer')
    await shot('#towns','towns')
    const charts = '.line-tabs[aria-label="街镇图表"]'
    await shot(charts,'rank')
    await press(p,'三元图')
    await shot(charts,'ternary')
    await press(p,'三维对比')
    await shot(charts,'3d')
    await press(p,'关联散点')
    await p.waitForSelector('.echarts-host canvas, #towns [role=alert]')
    assert.equal(await p.locator('#towns [role=alert]').count(),0,
      JSON.stringify({problems,alert:await p.locator('#towns [role=alert]').allTextContents()}))
    await shot(charts,'relation')
    await shot('#methods','model')
    await shot('.method-head','scores')
    await press(p,'不透水面')
    await shot('.method-head','weak')
    await shot('#accuracy','audit')
    await shot('.matrix','matrix')
    await shot('#sources','sources')
    await press(p,'查看历史区划与地名')
    await shot('#reference','history')
    await shot('.geo-plot','geo')
    await press(p,'三维地名')
    await shot('.geo-plot','cube')
    console.log('Layout '+width+' × '+height+' checked')
  } finally { await p.close() }
}

async function checkAnchor(p,id) {
  await p.waitForFunction(id=>{
    const item=document.getElementById(id)
    const nav=document.querySelector('.atlas-head').getBoundingClientRect().bottom
    const gap=parseFloat(getComputedStyle(item).scrollMarginTop)||0
    return Math.abs(item.getBoundingClientRect().top-nav-gap)<=2
  },id).catch(async e=>{
    const gap=await p.evaluate(id=>[document.getElementById(id)?.getBoundingClientRect().top,document.querySelector('.atlas-head').getBoundingClientRect().bottom],id)
    throw new Error('Anchor '+id+' at '+gap+' '+e.message)
  })
}
async function download(p,control) {
  const [item]=await Promise.all([p.waitForEvent('download'),control.click()])
  assert.equal(await item.failure(),null)
  const bytes=await readFile(await item.path())
  await item.delete()
  return bytes
}
async function interactions() {
  const p=await pageFor(1440,960)
  const waitText=(sel,value)=>p.waitForFunction(([q,v])=>document.querySelector(q)?.textContent.includes(v),[sel,value])
  const value=async(sel)=>p.locator(sel).first().innerText()
  const api=async url=>{
    const r=await p.request.get(base+'/api/v1/'+url)
    assert.equal(r.status(),200,url)
    return r.json()
  }
  const manifest=await api('manifest.json')
  const run=manifest.run_id
  const root='runs/'+run+'/'
  const {data:atlas}=await api(root+'atlas.json')
  const {data:analysis}=await api(manifest.resources.model_analysis.path)
  const area=analysis.models.object_extra_trees.expansion
  assert.equal(Object.keys(analysis.models).length,11)
  const analyze=async (endpoint,action)=>{
    const [r]=await Promise.all([p.waitForResponse(r=>r.url().endsWith('/analysis/'+endpoint)&&r.request().method()==='POST'),action()])
    assert.equal(r.status(),200,endpoint)
    assert.equal(r.request().postDataJSON().run_id,run)
    const json=await r.json()
    assert.equal(json.run_id,run)
    return json.data
  }
  try {
    assert.equal(manifest.data_origin,'observed')
    assert.equal(atlas.geo.points.length,859)
    assert.equal(atlas.geo.counts.length,390)
    assert.equal(atlas.landsat.cohort.pixels,1383725)
    assert.equal(atlas.reference_area.district.net_km2,89.474414)
    assert.equal(area.district.net_km2.toFixed(2),'108.62')
    assert.equal(area.townships.length,9)
    await visit(p,'/#surface')
    await checkAnchor(p,'surface')
    const spatial=p.locator('#surface')
    const joint=p.locator('#distribution')
    await waitText('#surface .sample-number','+0.517')
    assert.match(await value('#surface .sample-number'),/358\s*\/\s*400/)
    const graph=spatial.locator('canvas')
    const curve=spatial.getByRole('slider')
    const before=await curve.inputValue()
    await curve.press('ArrowLeft')
    assert.equal(+await curve.inputValue(),+before-1)
    await press(spatial,'南北')
    await press(spatial,'剖切')
    await button(spatial,'还原').waitFor()
    await press(spatial,'俯视')
    assert.equal(await button(spatial,'剖切').isDisabled(),true)
    await press(spatial,'立体')
    await press(spatial,'放大曲面')
    await spatial.locator('.expanded').waitFor()
    await p.keyboard.press('Escape')
    await spatial.locator('.expanded').waitFor({state:'detached'})
    await press(spatial,'东西')
    await press(spatial,'曲面复位')
    for (const [size,peak] of [[450,'+0.540'],[900,'+0.431'],[600,'+0.517']]) {
      await press(spatial,size+' m')
      await waitText('#surface .sample-number',peak)
    }
    for (const [year,peak] of [[1992,'0.688'],[2021,'0.801']]) {
      await press(spatial,String(year))
      await waitText('#surface .sample-number',peak)
    }
    await press(spatial,'降幅')
    await frame(p)
    const raw=(await download(p,button(spatial,'格网 CSV'))).toString('utf8')
    assert.equal(raw.trim().split('\n').length,67*53+1)
    assert.ok(raw.includes('0.516629'))
    const center=await analyze('probe',()=>spatial.locator('a[href="/#probe"]').click())
    assert.equal(center.pair.length,2)
    await checkAnchor(p,'probe')
    await press(p,'左右等分')
    await p.locator('.divider').press('ArrowLeft')
    assert.equal(await p.locator('.divider').getAttribute('aria-valuenow'),'48')
    await press(p,'自然色')
    await press(p,'短波红外')
    await press(p,'植被指数')
    const sample=p.locator('.sampling')
    const box=await sample.boundingBox()
    const pixel=await analyze('probe',()=>sample.click({position:{x:Math.floor(box.width*.25),y:Math.floor(box.height*.28)}}))
    assert.equal(pixel.pair.length,2)
    for(const observation of pixel.pair.filter(Boolean)) assert.equal(observation.bands.length,6)
    assert.ok(Math.abs(pixel.column-339)<5)
    const csv=await download(p,button(p,'导出取样 CSV'))
    assert.ok(csv.toString('utf8').includes(atlas.scenes[0].product_id))
    await p.locator('#probe a[href="/#surface"]').click()
    await checkAnchor(p,'surface')
    const grid=await api(root+'figures/spatial-600.json')
    const i=Math.floor((pixel.column-grid.start[0])/grid.block)
    const j=grid.y.length-1-Math.floor((pixel.row-grid.start[1])/grid.block)
    assert.equal(+await curve.inputValue(),j)
    assert.ok((await value('#surface .sample-number')).includes(grid.n[j][i]+' / 400'))
    await graph.press('ArrowRight')
    await frame(p)
    assert.ok((await value('#surface .sample-number')).includes(grid.n[j][i+1]+' / 400'))
    await top(p,'#change')
    await p.locator('.primary-nav a[href="/#surface"]').click()
    await checkAnchor(p,'surface')
    await top(p,'#distribution')
    for(const [step,peak] of [['0.02','14,411'],['0.01','3,745'],['0.025','22,746']]) {
      await press(joint,step)
      await waitText('#distribution .sample-number',peak)
    }
    await press(joint,'沿 2021')
    await press(joint,'剖切')
    await press(joint,'还原')
    console.log('Linked spectra, dual 3D surfaces, all resolutions, slice, CSV, and direct navigation checked')
    await top(p,'#change')
    await press(p,'转入')
    assert.ok((await value('.euler figcaption')).includes('123.60'))
    await press(p,'转移矩阵')
    await press(p,'可比区占比')
    assert.ok((await value('.change-matrix tfoot')).includes('100.00%'))
    await press(p,'面积交集')
    const towns=p.locator('#towns')
    const subset=await analyze('expansion',()=>press(towns.locator('.town-choices'),'大丰街道'))
    assert.equal(subset.groups.object_extra_trees.rows.length,8)
    await waitText('[data-test=town-aggregate]',subset.groups.object_extra_trees.aggregate.toFixed(2))
    assert.notEqual(subset.groups.object_extra_trees.aggregate,area.district.net_km2)
    await analyze('expansion',()=>towns.locator('.speed-link').click())
    await waitText('[data-test=town-aggregate]','108.62')
    await waitText('.ring-data h4','大丰街道')
    assert.deepEqual(await towns.locator('.ring-data tbody tr:nth-child(n+4) td:last-child').allTextContents(),['7','1'])
    await press(towns,'三元图')
    await press(towns,'完整三角')
    await press(towns,'顶角放大')
    await towns.locator('.town-readout a').click()
    await checkAnchor(p,'change')
    assert.ok((await value('.balance')).includes('大丰街道'))
    await p.getByLabel('用地变化范围').selectOption({label:'桂湖街道'})
    await waitText('.ratios','桂湖街道')
    await press(towns,'三维对比')
    await press(towns,'顺时针旋转')
    await press(towns,'重置视角')
    const rel=await analyze('associations',()=>press(towns,'关联散点'))
    assert.equal(rel.n,9)
    await towns.locator('.echarts-host canvas').waitFor()
    await press(towns,'明细')
    assert.equal(await towns.locator('tbody tr').count(),9)
    assert.equal(await p.locator('.pair-matrix .self').count(),11)
    await waitText('.model-delta strong','-4.97')
    await press(p,'1992 · 30 m')
    await waitText('.model-delta strong','+0.79')
    await waitText('[data-test=audit-oa]','92.14%')
    await press(p,'2021 · 30 m')
    await press(p,'像元 RF 对比 Stacking + DenseCRF，+24.11 个百分点')
    await waitText('.model-delta strong','+24.11')
    await press(p,'交换对比方法')
    await waitText('.model-delta strong','-24.11')
    await press(p,'2021 · 15 m')
    assert.equal(await p.locator('.pair-matrix .self').count(),9)
    await press(p,'不透水面')
    assert.equal(await p.locator('.weak-matrix button').count(),18)
    await press(p,'四类土地覆盖')
    await p.getByLabel('复核算法').selectOption('object_extra_trees')
    const audit=p.locator('#accuracy')
    await press(audit,'2021 年林草错分为耕地，查看矩阵')
    await waitText('.cell-explanation','785')
    await press(audit,'行占比')
    await waitText('.matrix-table button[aria-pressed=true]','16.6%')
    for(const c of ['建设用地','水体']) await analyze('accuracy',()=>press(audit,c))
    await waitText('[data-test=audit-oa]','64.44%')
    assert.equal(await audit.locator('.matrix-table tbody tr').count(),2)
    await analyze('accuracy',()=>press(audit,'全选'))
    await waitText('[data-test=audit-oa]','74.29%')
    console.log('Town filters, linked areas, method comparisons and confusion matrices checked')
    assert.equal(atlas.plates.length,5)
    for(const [index,plate] of atlas.plates.entries()) {
      await p.locator('.plate-choices button').nth(index).click()
      await p.locator('.paper img').evaluate(im=>im.decode())
      for(const type of ['pdf','svg','png']) {
        const link=p.locator('.downloads a[download$=".'+type+'"]')
        assert.ok((await link.getAttribute('href')).endsWith('/'+plate.id+'.'+type))
        const bytes=await download(p,link)
        if(type==='svg') assert.ok(bytes.toString('utf8',0,1100).includes('<svg'))
        else assert.ok(bytes.subarray(0,4).equals(type==='pdf'?Buffer.from('%PDF'):Buffer.from([137,80,78,71])))
      }
    }
    await press(p,'放大当前科研图')
    await press(p,'查看细节')
    await press(p,'关闭科研图')
    const data=await download(p,button(p,'导出全区及街镇 CSV'))
    assert.ok(data.toString('utf8').includes(String(area.district.net_km2)))
    assert.equal(data.toString('utf8').trim().split('\n').length,11)
    await visit(p,'/#reference')
    await checkAnchor(p,'reference')
    await press(p,'三维地名')
    assert.equal(await p.locator('.geo-space .tile').count(),390)
    await press(p,'收起历史地图')
    await checkAnchor(p,'geography')
    console.log('Five plates, 15 downloaded files, full CSV and historical data checked for '+run)
  } finally { await p.close() }
}

async function navigation() {
  const desk=await pageFor(1440,900,'no-preference')
  try {
    await visit(desk,'/')
    await desk.mouse.move(1180,420)
    await desk.mouse.wheel(0,445)
    await desk.waitForFunction(()=>scrollY>300 && Number(getComputedStyle(document.querySelector('.survey-lens')).opacity)<.55)
    await desk.locator('.primary-nav a[href="/#geography"]').click()
    await checkAnchor(desk,'geography')
    await desk.waitForFunction(()=>Number(getComputedStyle(document.querySelector('.scene-dock')).opacity)>.98)
    await desk.locator('.primary-nav a[href="/#surface"]').click()
    await checkAnchor(desk,'surface')
    await desk.waitForFunction(()=>document.querySelector('#surface canvas').width>500)
    await visit(desk,'/#sources')
    await checkAnchor(desk,'sources')
    await desk.goto(base+'/impervious')
    await desk.locator('.classifier-pair img').first().waitFor()
  } finally {await desk.close()}
  const phone=await pageFor(390,844)
  try {
    await visit(phone,'/#sources')
    await checkAnchor(phone,'sources')
    await press(phone,'打开目录')
    await phone.locator('dialog[open] a[href="/#distribution"]').tap()
    await checkAnchor(phone,'distribution')
    await button(phone.locator('#distribution'),'0.025').tap()
    await phone.locator('#distribution .sample-number').filter({hasText:'22,746'}).waitFor()
    await phone.goto(base+'/map')
    await phone.locator('.leaflet-image-layer').waitFor()
  } finally {await phone.close()}
  console.log('Scroll, deep links, mobile menu and touch checked')
}

// Capture only visible UI. Size the viewport to the chapter, keeping its real navigation and legends.
async function gallery() {
  const directory=out+'gallery/'
  await mkdir(directory,{recursive:true})
  const width=1600
  const p=await pageFor(width,960,'reduce',1.25)
  try {
    await visit(p,'/')
    async function capture(name,head,tail,space=48,foot=44) {
      let height
      if (typeof tail==='number') height=tail
      else {
        height=await p.evaluate(([head,tail,space,foot])=>Math.ceil(
          document.querySelector(tail).getBoundingClientRect().bottom-
          document.querySelector(head).getBoundingClientRect().top+
          document.querySelector('.atlas-head').clientHeight+space+foot
        ),[head,tail,space,foot])
      }
      await p.setViewportSize({width,height})
      await frame(p)
      await p.evaluate(([head,space])=>{
        const y=document.querySelector(head).getBoundingClientRect().top+scrollY
        scrollTo(0,Math.round(y-document.querySelector('.atlas-head').clientHeight-space))
      },[head,space])
      await frame(p)
      await p.evaluate(async()=>{await Promise.all(Array.from(document.images)
        .filter(im=>im.getBoundingClientRect().top<innerHeight&&im.getBoundingClientRect().bottom>0&&im.clientWidth>0)
        .map(im=>im.decode()))})
      await frame(p)
      assert.equal(await p.locator('[role=alert]:visible').count(),0)
      await p.screenshot({path:directory+name+'.png',animations:'disabled'})
      console.log(name,width,height)
    }
    await capture('01-新都遥感图志','#intro',960,0)
    await press(p,'左右等分')
    await p.mouse.move(3,3)
    await capture('02-两期卫星影像对照','#geography',998,0)
    await capture('03-植被指数空间曲面','#surface .surface-intro','#surface .scope',48)
    await p.locator('.speed-link').click()
    await p.locator('.town-display[aria-busy=false]').waitFor()
    await p.mouse.move(3,3)
    await capture('04-九街镇扩张对比','#towns .section-intro','#towns .town-grid')
    await capture('05-同址像元联合分布','#distribution .surface-intro','#distribution .scope')
    await capture('06-分类算法精度对照','#experiments .method-head','#experiments .model-detail',54)
    await capture('07-地类混淆与误差流向','#accuracy .section-intro','#accuracy .errors')
  } finally { await p.close() }
}

try {
  if (process.argv.includes('--gallery')) await gallery()
  else {
    if (!process.argv.includes('--layout-only')) {
      await interactions()
      await navigation()
    }
    for (const [w,h] of deviceSizes) {
      if (!options || options.includes(w)) await layouts(w,h)
    }
  }
  assert.deepEqual(problems,[])
} finally { if(problems.length) console.error(problems); await browser.close() }
