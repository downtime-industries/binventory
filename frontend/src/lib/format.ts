const money = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' });
const wholeMoney = new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 });
const number = new Intl.NumberFormat('en-US');

export const formatMoney = (value: number) => money.format(value);
export const formatWholeMoney = (value: number) => wholeMoney.format(value);
export const formatNumber = (value: number) => number.format(value);
export const plural = (count: number, noun: string) => `${formatNumber(count)} ${noun}${count === 1 ? '' : 's'}`;

// The API sends UTC timestamps without a zone suffix, which `new Date` would
// otherwise read as local time.
export const parseApiDate = (value: string) => new Date(/(Z|[+-]\d\d:?\d\d)$/.test(value) ? value : `${value}Z`);

export const formatDateTime = (value: string) =>
  parseApiDate(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });

export const formatDate = (value: string) => parseApiDate(value).toLocaleDateString(undefined, { dateStyle: 'medium' });

// A plain day, YYYY-MM-DD. Read as a timestamp it would show as the day
// before anywhere west of London.
export const formatDay = (value: string) => {
  const [year, month, day] = value.split('-').map(Number);
  return new Date(year, month - 1, day).toLocaleDateString(undefined, { dateStyle: 'medium' });
};

const BYTE_UNITS = [
  { name: 'GB', size: 1e9 },
  { name: 'MB', size: 1e6 },
  { name: 'KB', size: 1e3 },
];
export const byteUnit = (bytes: number) => BYTE_UNITS.find(({ size }) => bytes >= size) ?? BYTE_UNITS[1];
export const formatBytes = (bytes: number) => {
  if (bytes === 0) return '0';
  const { name, size } = byteUnit(bytes);
  return `${number.format(Number((bytes / size).toFixed(1)))} ${name}`;
};

export const formatAgo = (value: string) => {
  const minutes = Math.floor((Date.now() - parseApiDate(value).getTime()) / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} hr ago`;
  const days = Math.floor(hours / 24);
  if (days < 30) return days === 1 ? 'yesterday' : `${days} days ago`;
  return formatDate(value);
};
