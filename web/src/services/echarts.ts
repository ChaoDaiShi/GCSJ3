export type Chart = {
  setOption(option: object, settings?: object): void
  resize(): void
  dispose(): void
  on(event: string, callback: (point: unknown) => void): void
  getDataURL(options: { type: 'png'; pixelRatio: number; backgroundColor: string }): string
}

type ChartLibrary = { init(element: HTMLElement): Chart }
const browser = window as Window & { echarts?: ChartLibrary }
let loading: Promise<ChartLibrary> | undefined

export function loadCharts() {
  loading ??= new Promise<ChartLibrary>((resolve, reject) => {
    const script = document.createElement('script')
    script.src = '/vendor/echarts.min.js'
    script.onload = () => browser.echarts ? resolve(browser.echarts) : reject(new Error('ECharts unavailable'))
    script.onerror = () => reject(new Error('ECharts could not load'))
    document.head.appendChild(script)
  }).catch((cause) => {
    loading = undefined
    throw cause
  })
  return loading
}
