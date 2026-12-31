import { useLoans } from '../../hooks/useLoans';
import { formatDate, formatNumber } from '../../lib/format';

const SHOWN = 5;

// Who has had this item before. Nothing until it has been returned once.
const LoanHistory = ({ itemId }: { itemId: number }) => {
  const { data } = useLoans({ item_id: itemId, status: 'returned', limit: SHOWN });
  if (!data?.total) return null;
  return (
    <section>
      <h3 className="text-label text-muted">borrowed before</h3>
      <ul className="mt-2 space-y-1 text-sm">
        {data.loans.map((loan) => (
          <li key={loan.id} className="break-words">
            {loan.borrower_name ?? 'someone'}
            <span className="text-muted">
              , {loan.quantity > 1 && `${formatNumber(loan.quantity)}, `}
              {formatDate(loan.taken_at)} to {loan.returned_at && formatDate(loan.returned_at)}
            </span>
          </li>
        ))}
      </ul>
      {data.total > SHOWN && <p className="mt-1 text-sm text-muted">and {data.total - SHOWN} more</p>}
    </section>
  );
};

export default LoanHistory;
