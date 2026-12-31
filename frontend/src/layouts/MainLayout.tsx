import { Link, Outlet } from 'react-router-dom';
import { PlusIcon } from '@heroicons/react/24/outline';
import { Sidebar, TabBar } from '../components/common/Navigation';
import Logo from '../components/common/Logo';
import SearchBar from '../components/common/SearchBar';
import ItemDetailModal from '../components/items/ItemDetailModal';
import NewItemModal from '../components/items/NewItemModal';
import { ButtonLink } from '../components/ui';
import { useRole } from '../hooks/useRole';
import { useOverlayLinks } from '../lib/links';

const MainLayout = () => {
  const { newItemLink } = useOverlayLinks();
  const { isBorrower } = useRole();

  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b bg-bg px-4 py-3 md:px-8">
          <Link to="/" className="md:hidden">
            <Logo />
          </Link>
          <SearchBar />
          {!isBorrower && (
            <ButtonLink to={newItemLink()} variant="primary" icon={PlusIcon} className="hidden md:inline-flex">
              add item
            </ButtonLink>
          )}
        </header>
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 pb-28 pt-6 md:px-8 md:pb-12 md:pt-8">
          <Outlet />
        </main>
      </div>
      <TabBar />
      <ItemDetailModal />
      {!isBorrower && <NewItemModal />}
    </div>
  );
};

export default MainLayout;
