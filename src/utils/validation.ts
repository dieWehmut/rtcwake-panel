const MIN_DELAY_SECONDS = 60
const MAX_DELAY_SECONDS = 30 * 24 * 60 * 60

export function validateDelay(minutes: number): string | null {
  if (!Number.isFinite(minutes)) return '请输入有效的分钟数'
  if (!Number.isInteger(minutes)) return '分钟数必须为整数'
  if (minutes < 1 || minutes > MAX_DELAY_SECONDS / 60) {
    return '延迟时间须在 1 到 43200 分钟之间'
  }
  return null
}

export function validateAt(epochSeconds: number, nowSeconds: number): string | null {
  if (!Number.isFinite(epochSeconds) || !Number.isFinite(nowSeconds)) return '请输入有效的开机时刻'
  if (!Number.isInteger(epochSeconds)) return '开机时刻必须精确到秒'
  if (epochSeconds < nowSeconds + MIN_DELAY_SECONDS) return '开机时刻必须至少比当前时间晚 60 秒'
  if (epochSeconds > nowSeconds + MAX_DELAY_SECONDS) return '开机时刻不能超过 30 天'
  return null
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

export function toLocalInputValue(date: Date): string {
  if (Number.isNaN(date.getTime())) return ''
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function fromLocalInputValue(value: string): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value)
  if (!match) return null
  const [, year, month, day, hour, minute] = match
  const date = new Date(Number(year), Number(month) - 1, Number(day), Number(hour), Number(minute))
  if (
    date.getFullYear() !== Number(year) ||
    date.getMonth() !== Number(month) - 1 ||
    date.getDate() !== Number(day) ||
    date.getHours() !== Number(hour) ||
    date.getMinutes() !== Number(minute)
  ) {
    return null
  }
  return Math.floor(date.getTime() / 1000)
}
