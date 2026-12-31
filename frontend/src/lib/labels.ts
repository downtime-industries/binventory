export type Scanned = { kind: 'item' | 'place'; id: number };

// What a QR label says: a link that ends in /i/<id> or /p/<id>.
export const readLabel = (text: string): Scanned | null => {
  const match = /^https?:\/\/[^/\s]+\/([ip])\/(\d{1,10})\/?$/i.exec(text.trim());
  return match && { kind: match[1].toLowerCase() === 'i' ? 'item' : 'place', id: Number(match[2]) };
};
