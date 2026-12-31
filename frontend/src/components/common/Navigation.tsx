import { ComponentType, SVGProps, useEffect, useState } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { PlusIcon } from '@heroicons/react/24/outline';
import { authAPI } from '../../api/api';
import { useTheme } from '../../context/ThemeContext';
import { useStats } from '../../hooks/useItems';
import { useRole } from '../../hooks/useRole';
import { useMe } from '../../hooks/useMe';
import { cx } from '../../lib/cx';
import { useOverlayLinks } from '../../lib/links';
import Modal from '../ui/Modal';
import Logo from './Logo';
import {
  CardPictogram,
  DeskPictogram,
  ChipPictogram,
  DisplayPictogram,
  GaugePictogram,
  LeavePictogram,
  MorePictogram,
  OutPictogram,
  PeoplePictogram,
  PersonPictogram,
  ReportPictogram,
  ShelfPictogram,
  TagPictogram,
  ThingPictogram,
  TrainingPictogram,
} from './Pictograms';
import { MARKETING_URL } from '../../lib/marketing';
import WorkspaceSwitcher from './WorkspaceSwitcher';

interface Destination {
  to: string;
  label: string;
  icon: ComponentType<SVGProps<SVGSVGElement>>;
  // Other paths that belong to this section, so it stays marked on them.
  also?: RegExp;
}

const INVENTORY: Destination[] = [
  { to: '/', label: 'dashboard', icon: DisplayPictogram },
  { to: '/items', label: 'items', icon: ThingPictogram },
  { to: '/locations', label: 'places', icon: ShelfPictogram, also: /^\/((areas|containers|bins)\/|labels$)/ },
  { to: '/checked-out', label: 'checked out', icon: OutPictogram },
  { to: '/tags', label: 'tags', icon: TagPictogram },
  { to: '/report', label: 'insurance report', icon: ReportPictogram },
];

const BORROWER: Destination[] = INVENTORY.filter(({ to }) => to !== '/report').map((destination) =>
  destination.to === '/checked-out' ? { ...destination, label: 'borrowed' } : destination
);

const useInventoryRows = () => (useRole().isBorrower ? BORROWER : INVENTORY);

const WORKSPACE: Destination[] = [
  { to: '/members', label: 'members', icon: PeoplePictogram },
  { to: '/front-desk', label: 'front desk', icon: DeskPictogram },
  { to: '/training', label: 'training', icon: TrainingPictogram },
  { to: '/mcp-access', label: 'agent access', icon: ChipPictogram },
];

// The selected destination's pictogram is lit.
const LIT = '[&_[data-solid]]:fill-blue';

const rowClass = 'flex min-h-[46px] w-full items-center gap-3.5 rounded px-3 text-left text-title font-light transition-colors';

const NavRow = ({ to, label, icon: Icon, also, count }: Destination & { count?: number }) => {
  const { pathname } = useLocation();
  return (
    <NavLink
      to={to}
      end={to === '/'}
      className={({ isActive }) =>
        cx(
          rowClass,
          isActive || also?.test(pathname) ? `text-ink ${LIT}` : 'text-muted hover:text-ink'
        )
      }
    >
      <Icon className="h-7 w-7 flex-none" aria-hidden />
      <span className="flex-1">{label}</span>
      {!!count && <span className="text-base text-green-ink">{count}</span>}
    </NavLink>
  );
};

const ThemeSwitch = () => {
  const { darkMode, toggleDarkMode } = useTheme();
  return (
    <button
      role="switch"
      aria-checked={darkMode}
      aria-label="Black theme"
      onClick={toggleDarkMode}
      className={cx(rowClass, 'text-muted hover:text-ink')}
    >
      <span className="relative h-[18px] w-7 flex-none rounded-sm border border-control" aria-hidden>
        <span
          className={cx(
            'absolute top-0.5 h-3 w-[10px] rounded-[1px] bg-ink transition-[left]',
            darkMode ? 'left-[14px]' : 'left-0.5'
          )}
        />
      </span>
      {darkMode ? 'black' : 'grey'}
    </button>
  );
};

const WorkspaceRows = () => {
  const { data: me } = useMe();
  const { isBorrower } = useRole();
  return (
    <>
      {WORKSPACE.filter(({ to }) => !isBorrower || to === '/mcp-access').map((destination) => (
        <NavRow key={destination.to} {...destination} />
      ))}
      {MARKETING_URL && !isBorrower && <NavRow to="/billing" label="billing" icon={CardPictogram} />}
      {me?.is_admin && <NavRow to="/admin" label="admin" icon={GaugePictogram} />}
    </>
  );
};

const SessionRows = () => (
  <>
    <NavRow to="/account" label="account" icon={PersonPictogram} />
    <ThemeSwitch />
    <button onClick={() => authAPI.logout()} className={cx(rowClass, 'text-muted hover:text-ink')}>
      <LeavePictogram className="h-7 w-7 flex-none" aria-hidden />
      log out
    </button>
  </>
);

export const Sidebar = () => {
  const { data: stats } = useStats();
  const rows = useInventoryRows();
  return (
    <aside className="sticky top-0 hidden h-screen w-60 flex-none flex-col overflow-y-auto border-r px-3 py-5 md:flex">
      <Link to="/" className="px-3">
        <Logo />
      </Link>
      <nav aria-label="Main" className="mt-8 space-y-0.5">
        {rows.map((destination) => (
          <NavRow
            key={destination.to}
            {...destination}
            count={destination.to === '/checked-out' ? stats?.checked_out_count : undefined}
          />
        ))}
      </nav>
      <nav aria-label="Workspace" className="mt-6 space-y-0.5 border-t pt-6">
        <WorkspaceRows />
      </nav>
      <div className="mt-auto space-y-0.5 pt-6">
        <div className="px-3 pb-3">
          <WorkspaceSwitcher />
        </div>
        <SessionRows />
      </div>
    </aside>
  );
};

const tabClass = 'flex min-h-[56px] flex-1 flex-col items-center justify-center gap-0.5 text-label';

export const TabBar = () => {
  const [isMoreOpen, setIsMoreOpen] = useState(false);
  const { newItemLink } = useOverlayLinks();
  const { isBorrower } = useRole();
  const rows = useInventoryRows();
  const { pathname } = useLocation();

  useEffect(() => setIsMoreOpen(false), [pathname]);

  const tab = ({ to, label, icon: Icon, also }: Destination) => (
    <NavLink
      key={to}
      to={to}
      end={to === '/'}
      className={({ isActive }) => cx(tabClass, isActive || also?.test(pathname) ? `text-ink ${LIT}` : 'text-muted')}
    >
      <Icon className="h-6 w-6" aria-hidden />
      {label}
    </NavLink>
  );

  return (
    <>
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-40 flex border-t bg-bg pb-[env(safe-area-inset-bottom)] md:hidden"
      >
        {rows.slice(0, 2).map(tab)}
        {!isBorrower && (
          <Link to={newItemLink()} aria-label="Add item" className={tabClass}>
            <span className="flex cap h-10 w-10 items-center justify-center rounded bg-green text-black [--side:var(--green-side)]">
              <PlusIcon className="h-5 w-5" aria-hidden />
            </span>
          </Link>
        )}
        {tab(rows[2])}
        <button onClick={() => setIsMoreOpen(true)} className={cx(tabClass, 'text-muted')}>
          <MorePictogram className="h-6 w-6" aria-hidden />
          more
        </button>
      </nav>

      <Modal open={isMoreOpen} onClose={() => setIsMoreOpen(false)} title="more">
        <div className="space-y-0.5 p-2">
          {rows.slice(3).map((destination) => (
            <NavRow key={destination.to} {...destination} />
          ))}
          <WorkspaceRows />
          <SessionRows />
          <div className="px-3 py-3">
            <WorkspaceSwitcher />
          </div>
        </div>
      </Modal>
    </>
  );
};
