import type { Item, Loan } from '../types';
import { formatDay, formatNumber } from './format';

// Today where this person is, as YYYY-MM-DD.
export const today = (daysFromNow = 0) => {
  const day = new Date();
  day.setDate(day.getDate() + daysFromNow);
  return [day.getFullYear(), day.getMonth() + 1, day.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
};

type Due = Pick<Loan, 'due_on'> & Partial<Pick<Loan, 'returned_at'>>;

// The server doesn't know what day it is here, so it waits a little longer
// before calling something overdue.
export const isOverdue = (loan: Due) => !loan.returned_at && !!loan.due_on && loan.due_on < today();

export const dueLabel = (loan: Due) => {
  if (!loan.due_on) return null;
  if (isOverdue(loan)) return `overdue since ${formatDay(loan.due_on)}`;
  return loan.due_on === today() ? 'due today' : `due ${formatDay(loan.due_on)}`;
};

// "2 × Drill bits", or only the name when there's one of it.
export const counted = (loan: Loan, name = loan.item_name) =>
  loan.quantity > 1 ? `${formatNumber(loan.quantity)} × ${name}` : name;

export interface OpenLoan {
  item: Item;
  loan: Loan;
}

// One line for each time something was taken: overdue first, then the latest.
export const openLoans = (items: Item[], onlyMine: boolean): OpenLoan[] =>
  items
    .flatMap((item) => item.loans.map((loan) => ({ item, loan })))
    .filter(({ loan }) => !onlyMine || loan.mine)
    .sort((a, b) => Number(isOverdue(b.loan)) - Number(isOverdue(a.loan)) || b.loan.id - a.loan.id);
