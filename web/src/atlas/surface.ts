import { axisMax } from './plot'

// Orthographic data-space projection. The zero of the display box is separate
// from the analytical z scale. A missing vertex never generates a surface face.
export type Field = 'decline' | 'early' | 'late' | 'joint'
export type Matrix = (number | null)[][]
export interface Grid {
  kind:'spatial'|'joint'
  x:number[]
  y:number[]
  fields:Partial<Record<Field,Matrix>>
  resolution:number
  population:number
  cells:number
  outside:number
  n?:number[][]
  start?:[number,number]
  block?:number
  ratio?:number
  insufficient?:number
}
export interface View { yaw:number; elevation:number; zoom:number }
export type Index = { i:number; j:number }
export type Theme = { ink:string; muted:string; rule:string; background:string; dark:boolean }
export type Palette = Record<'decline'|'vegetation'|'joint',string[]>
type XYZ = [number,number,number]
type XY = [number,number]
type RGB = [number,number,number]
const unit = (v:number) => Math.min(1,Math.max(0,v))
const radian = Math.PI / 180
const floor = -.31

export function getScale(grid:Grid,key:Field) {
  const z=grid.fields[key]!
  let lo=Infinity, hi=-Infinity
  let max:Index={i:0,j:0}
  z.forEach((line,j)=>line.forEach((v,i)=>{
    if (v==null) return
    if (v>hi) { hi=v;max={i,j} }
    if (v<lo) lo=v
  }))
  const upper=axisMax(hi)
  const domain:XY= key==='decline'?[-.30,.60]:key==='joint'?[0,upper]:[0,.9]
  const ticks = key==='decline'?[-.30,-.15,0,.15,.30,.45,.60]:key==='joint'?[0,.25,.5,.75,1].map(v=>v*upper):[0,.15,.30,.45,.60,.75,.90]
  return {lo,hi,domain,max,ticks,z}
}

export function colorLookup(colors:string[]) {
  const rgb:RGB[]=colors.map(hex=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)) as RGB)
  return (t:number) => {
    const u=unit(t)*(rgb.length-1),j=Math.min(rgb.length-2,Math.floor(u))
    return rgb[j].map((v,k)=>Math.round(v+(rgb[j+1][k]-v)*(u-j))) as RGB
  }
}

function contours(z:Matrix,level:number) {
  const lines:[XY,XY][]=[]
  for(let j=0;j<z.length-1;j++) for(let i=0;i<z[j].length-1;i++){
    const v=[z[j][i],z[j][i+1],z[j+1][i+1],z[j+1][i]]
    if(v.some(n=>n==null)) continue
    const x=[i,i+1,i+1,i],y=[j,j,j+1,j+1]
    const p:XY[]=[]
    for(let k=0;k<4;k++) {
      const r=(k+1)%4, a=v[k]!,b=v[r]!
      if((a<level)===(b<level)) continue
      const u=(level-a)/(b-a)
      p.push([x[k]+u*(x[r]-x[k]),y[k]+u*(y[r]-y[k])])
    }
    if(p.length===2)lines.push([p[0],p[1]])
    if(p.length===4){
      const middle=(v[0]!+v[1]!+v[2]!+v[3]!)/4
      if((middle<level)!==(v[0]!<level)) lines.push([p[3],p[0]],[p[1],p[2]])
      else lines.push([p[0],p[1]],[p[2],p[3]])
    }
  }
  return lines
}

export function prepare(grid:Grid,key:Field,palette:Palette) {
  const scale=getScale(grid,key)
  const { z,domain:[low,high] }=scale
  const joint=key==='joint'
  const colors=palette[joint?'joint':key==='decline'?'decline':'vegetation']
  const color=colorLookup(colors)
  const norm=(value:number)=>(value-low)/(high-low)
  const nx=grid.x.length,ny=grid.y.length
  const levels=Array.from({length:11},(_,i)=>low+(high-low)*(i+1)/12)
  const iso=levels.map(level=>({level,lines:contours(z,level)}))
  const ratio=joint? .89:(ny-1)/(nx-1)
  const region=(i:number,j:number,value:number):XYZ=>[i*2/(nx-1)-1,(j*2/(ny-1)-1)*ratio,value]
  const vertices=z.flatMap((row,j)=>row.map((value,i)=>region(i,j,value==null?floor:norm(value))))
  const base=vertices.map(([x,y])=>[x,y,floor] as XYZ)
  const quads=[]
  for(let j=0;j<ny-1;j++)for(let i=0;i<nx-1;i++) {
    const k=j*nx+i
    const q=[k,k+1,k+nx+1,k+nx]
    const heights=q.map(p=>vertices[p][2])
    if(heights.some(v=>v===floor))continue
    const t=heights.reduce((s,n)=>s+n,0)/4
    const fill=color(t)
    const shade=Math.max(.77,Math.min(1.06,1+(heights[0]+heights[1]-heights[2]-heights[3])*.36))
    quads.push({i,j,k,q,t,color:'rgb('+fill.map(v=>Math.round(v*shade)).join(',')+')'})
  }
  return {grid, key, scale, colors, iso, ratio, vertices, base, quads, region, nx,ny}
}
type Surface = ReturnType<typeof prepare>
export function drawSurface(ctx:CanvasRenderingContext2D,w:number,h:number,
  model:Surface,camera:View,theme:Theme,selection:Index,axis:'x'|'y',cut:boolean) {
  const {grid,scale,vertices,base,nx,ny,ratio,region,key,quads,iso}=model
  const joint=key==='joint'
  const compact=w<550, small=w<410
  const fontSize=small?10:compact?11:w>1050?14:12
  const cos=Math.cos(camera.yaw*radian),sin=Math.sin(camera.yaw*radian)
  const up=Math.sin(camera.elevation*radian),across=Math.cos(camera.elevation*radian)
  const plan=camera.elevation>=87
  const nearX=sin>=0?0:nx-1,nearY=cos>=0?0:ny-1
  const farX=nx-1-nearX,farY=ny-1-nearY
  const spanX=Math.abs(cos)+Math.abs(sin)*ratio
  const spanY=(Math.abs(sin)+Math.abs(cos)*ratio)*up
  const rise=(joint ? .90 : .73) * (compact ? 1.22 : 1)
  const fullY=2*spanY+(1-floor)*across*rise
  const k=camera.zoom * Math.min((w-(small?69:compact?84:111))/(spanX*2),(h-(compact?82:90))/fullY)
  const centerX=w*.5+(plan?0:compact?5:7)
  const centerY=h*.5+(1+floor)*across*k*rise/2-5
  const project=([x,y,z]:XYZ):XY=> [centerX+(x*cos-y*sin)*k,centerY-(up*(x*sin+y*cos)+z*rise*across)*k]
  const at=(i:number,j:number,z:number) => project(region(i,j,z))
  const line=(points:XY[],color:string,thickness=1,dash:number[]=[])=>{
    if(!points.length)return
    ctx.beginPath()
    for(const [x,y] of points)ctx.lineTo(x,y)
    ctx.strokeStyle=color;ctx.lineWidth=thickness;ctx.setLineDash(dash);ctx.stroke()
    if(dash.length)ctx.setLineDash([])
  }
  function label(str:string,xy:XY,align:CanvasTextAlign='center',color=theme.muted,size=fontSize,weight=450) {
    ctx.font=weight+' '+size+'px "IBM Plex Mono","Microsoft YaHei",sans-serif'
    ctx.fillStyle=color;ctx.textAlign=align;ctx.textBaseline='middle'
    ctx.fillText(str,...xy)
  }
  const xyz=vertices.map(project),xy=base.map(project)
  const mid=at((nx-1)/2,(ny-1)/2,floor)
  const depth=(i:number,j:number)=>i*sin/(nx-1)+j*ratio*cos/(ny-1)
  const ordered=quads.map((f,id)=>({id,d:depth(f.i,f.j)})).sort((a,b)=>b.d-a.d)
  const sides=[at(0,0,floor),at(nx-1,0,floor),at(nx-1,ny-1,floor),at(0,ny-1,floor)]
  ctx.lineJoin='round'
  ctx.clearRect(0,0,w,h)
  ctx.fillStyle=theme.background;ctx.fillRect(0,0,w,h)
  const zt=scale.ticks
  const zSpan=scale.domain[1]-scale.domain[0]
  const tickZ=(v:number)=>(v-scale.domain[0])/zSpan
  function ticks(items:number[],step:number) {
    const a=items[0],b=items.at(-1)!
    return Array.from({length:Math.floor((b+1e-8)/step)-Math.ceil((a-1e-8)/step)+1},(_,t)=>{
      const value=(Math.ceil((a-1e-8)/step)+t)*step
      return { index:(value-a)*(items.length-1)/(b-a),str:String(+value.toFixed(2)) }
    })
  }
  const xt=ticks(grid.x,joint? .2:10), yt=ticks(grid.y,joint? .2:10)
  if(!plan) {
    for(const t of zt)line([at(nearX,farY,tickZ(t)),at(farX,farY,tickZ(t)),at(farX,nearY,tickZ(t))],theme.rule,.7)
    for(const {index:i} of xt)line([at(i,farY,floor),at(i,farY,1)],theme.rule,.65)
    for(const {index:j} of yt)line([at(farX,j,floor),at(farX,j,1)],theme.rule,.65)
    for(const [i,j] of [[nearX,farY],[farX,farY],[farX,nearY]])line([at(i,j,floor),at(i,j,1)],theme.rule,.85)
  }
  ctx.globalAlpha=theme.dark? .62:.39
  for(const f of quads){
    ctx.beginPath()
    for(const p of f.q)ctx.lineTo(...xy[p])
    ctx.closePath();ctx.fillStyle=f.color;ctx.strokeStyle=f.color;ctx.lineWidth=.75;ctx.fill();ctx.stroke()
  }
  ctx.globalAlpha=1
  for(const {lines} of iso){
    ctx.beginPath()
    for(const [a,b] of lines){ctx.moveTo(...at(...a,floor));ctx.lineTo(...at(...b,floor))}
    ctx.strokeStyle=theme.dark?'#c5e8edb3':'#33516b99';ctx.lineWidth=.66;ctx.stroke()
  }
  for(const {index:i} of xt)line([at(i,nearY,floor),at(i,farY,floor)],theme.rule,.61)
  for(const {index:j} of yt)line([at(nearX,j,floor),at(farX,j,floor)],theme.rule,.61)
  line([...sides,sides[0]],theme.rule,.9)
  const shown=ordered.filter(({id})=>{
    if (!cut || plan) return true
    const f=quads[id]
    return axis==='x' ? (nearY===0?f.j>=selection.j:f.j<selection.j)
      : (nearX===0?f.i>=selection.i:f.i<selection.i)
  })
  const selected=selection.i+selection.j*nx
  const trace=(coordinates:XY[],color:string,thickness:number,dash:number[]=[])=>{
    let group:XY[]=[]
    for(let n=0;n<(axis==='x'?nx:ny);n++) {
      const idx=axis==='x'?selection.j*nx+n:n*nx+selection.i
      if(vertices[idx][2]===floor){ line(group,color,thickness,dash);group=[] }
      else group.push(coordinates[idx])
    }
    line(group,color,thickness,dash)
  }
  if(!plan)trace(xy,theme.dark?'#efde9b':'#134767',1.25,[3,2])
  const edge=theme.dark?'rgba(234,252,255,.34)':'rgba(255,255,255,.66)'
  const gridStroke=compact? .38:.54
  for(const {id} of shown) {
    const f=quads[id]
    ctx.beginPath()
    for(const p of f.q)ctx.lineTo(...xyz[p])
    ctx.closePath()
    ctx.fillStyle=f.color;ctx.fill()
    ctx.strokeStyle=f.color;ctx.lineWidth=.75;ctx.stroke()
    ctx.strokeStyle=edge;ctx.lineWidth=gridStroke;ctx.stroke()
  }
  if(plan) {
    for(const {lines} of iso) {
      ctx.beginPath()
      for(const [a,b] of lines){ ctx.moveTo(...at(...a,floor));ctx.lineTo(...at(...b,floor)) }
      ctx.lineWidth=.95;ctx.strokeStyle=theme.dark?'#102737ac':'#172c42b4';ctx.stroke()
    }
  }
  const accent=theme.dark?'#fff4ae':'#ffffff'
  trace(xyz,'#142e3aab',3.25)
  trace(xyz,accent,1.5)
  if(vertices[selected][2]!==floor) {
    const point=xyz[selected]
    if(!plan)line([point,xy[selected]],theme.dark?'#fff7ba':'#163748',1.3,[3.5,3.5])
    ctx.save();ctx.translate(...point);ctx.rotate(Math.PI*.25)
    ctx.fillStyle='#ffd15d';ctx.fillRect(-4.4,-4.4,8.8,8.8)
    ctx.strokeStyle='#162930';ctx.lineWidth=1.5;ctx.strokeRect(-4.4,-4.4,8.8,8.8);ctx.restore()
  }
  // Place ticks outside the box, independently of data height.
  const xends=[at(0,nearY,floor),at(nx-1,nearY,floor)]
  const yends=[at(nearX,0,floor),at(nearX,ny-1,floor)]
  function axisLabels(ends:XY[],marks:{index:number;str:string}[],count:number,title:string) {
    const [a,b]=ends
    const dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy)
    const sign=(-dy*(a[0]-mid[0])+dx*(a[1]-mid[1]))>0?1:-1
    const ex=-dy/len*sign,ey=dx/len*sign
    const xyAt=(r:number,d:number):XY=>[a[0]+dx*r+d*ex,a[1]+dy*r+d*ey]
    const widthNeeded=joint?29:37
    const stride=Math.max(1,Math.ceil(marks.length*widthNeeded/len))
    for(const [j,t] of marks.entries()) {
      const r=t.index/(count-1)
      line([xyAt(r,0),xyAt(r,4)],theme.muted,.8)
      if(j%stride)continue
      const [x,y]=xyAt(r,Math.abs(ey)<.6?20:14)
      if(x>12 && x<w-12 && y>7 && y<h-7) label(t.str,[x,y])
    }
    const pos=xyAt(.5,Math.abs(ey)<.6?40:32)
    let angle=Math.atan2(dy,dx)
    if(angle>Math.PI/2)angle-=Math.PI
    if(angle < -Math.PI/2)angle+=Math.PI
    ctx.save();ctx.translate(Math.max(10,Math.min(w-10,pos[0])),Math.max(10,Math.min(h-10,pos[1])))
    ctx.rotate(angle);label(title,[0,0],'center',theme.ink,fontSize+.5,550);ctx.restore()
  }
  axisLabels(xends,xt,nx,joint?'1992 NDVI':'东向 / km')
  axisLabels(yends,yt,ny,joint?'2021 NDVI':'北向 / km')
  if(!plan&&across*k*rise>60) {
    const left=at(nearX,farY,0)[0]<at(farX,nearY,0)[0]?[nearX,farY]:[farX,nearY]
    const axisTop=at(left[0],left[1],1)
    const stride=Math.ceil((zt.length-1)*(fontSize+4)/(across*k*rise))
    line([axisTop,at(left[0],left[1],floor)],theme.rule,.85)
    zt.forEach((t,index)=>{
      if(index%stride)return
      const [x,y]=at(left[0],left[1],tickZ(t))
      if(y<10||y>h-8||x<22)return
      const str=joint&&t>=1000?+(t/1000).toFixed(2)+'k':joint?String(t):t.toFixed(2)
      label(str,[x-6,y],'right',theme.muted,fontSize-1)
    })
    const name=joint?'像元数':key==='decline'?'NDVI 降幅':'平均 NDVI'
    label(name,[Math.max(5,axisTop[0]-32),Math.max(11,axisTop[1]-20)],'left',theme.ink,fontSize,550)
  }
  // Hit testing uses the actual projected facets in reverse paint order.
  return (x:number,y:number):Index|null=>{
    for(let n=shown.length-1;n>=0;n--){
      const ids=quads[shown[n].id].q
      let inside=false
      for(let a=0,b=3;a<4;b=a++){
        const [x0,y0]=xyz[ids[a]],[x1,y1]=xyz[ids[b]]
        if ((y0>y)!==(y1>y) && x<(x1-x0)*(y-y0)/(y1-y0)+x0) inside=!inside
      }
      if(inside){
        const d=(id:number)=>(xyz[id][0]-x)**2+(xyz[id][1]-y)**2
        const p=ids.reduce((a,b)=>d(a)<d(b)?a:b)
        return {i:p%nx,j:Math.floor(p/nx)}
      }
    }
    return null
  }
}
