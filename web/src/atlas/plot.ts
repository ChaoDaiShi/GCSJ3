// Four equal intervals, rounded up to include the observed maximum.
export const axisMax = (value:number) => {
  const scale = 10 ** Math.floor(Math.log10(value / 4))
  return Math.ceil(value / scale / 4) * scale * 4
}
