import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useTheme } from '../../context/ThemeContext'
import { authAPI } from '../../api/api'
import SearchBar from './SearchBar'
import WorkspaceSwitcher from './WorkspaceSwitcher'
import { MoonIcon, SunIcon, ArrowRightOnRectangleIcon, UserGroupIcon, KeyIcon, CreditCardIcon, ArchiveBoxArrowDownIcon } from '@heroicons/react/24/outline'
import { Bars3Icon as MenuIcon, XMarkIcon as XIcon } from '@heroicons/react/24/outline'

const MARKETING_URL = import.meta.env.VITE_MARKETING_URL || ''
const billingEnabled = Boolean(MARKETING_URL)

const Header = () => {
  const { darkMode, toggleDarkMode } = useTheme()
  const [isMenuOpen, setIsMenuOpen] = useState(false)
  const [billingPending, setBillingPending] = useState(false)

  const handleLogout = () => {
    authAPI.logout();
  }

  const handleBillingClick = async () => {
    setBillingPending(true);
    try {
      const token = await authAPI.getBillingToken();
      window.location.href = `${MARKETING_URL}/?token=${encodeURIComponent(token)}#pricing`;
    } catch {
      // Signed handoff failed (billing not configured server-side, or the
      // request itself failed) - send them to the marketing site anyway so
      // they can still get to billing by entering their email manually.
      window.location.href = `${MARKETING_URL}/#pricing`;
    } finally {
      setBillingPending(false);
    }
  }

  return (
    <header className="bg-white shadow-sm dark:bg-gray-800 transition-colors duration-200">
      <div className="container mx-auto px-4 py-4">
        <div className="flex justify-between items-center">
          <div className="flex items-center space-x-4">
            {/* Logo */}
            <Link to="/" className="flex items-center">
              <span className="text-2xl font-bold text-blue-600 dark:text-blue-400">Binventory</span>
            </Link>
            
            {/* Mobile menu button */}
            <button
              className="md:hidden p-2 rounded-md text-gray-500 hover:text-gray-700 dark:text-gray-400 dark:hover:text-white"
              onClick={() => setIsMenuOpen(!isMenuOpen)}
            >
              {isMenuOpen ? (
                <XIcon className="h-6 w-6" />
              ) : (
                <MenuIcon className="h-6 w-6" />
              )}
            </button>
          </div>
          
          {/* Desktop Navigation */}
          <div className="hidden md:flex items-center space-x-4">
            <SearchBar />
            <WorkspaceSwitcher />
            <Link
              to="/checked-out"
              className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
              aria-label="Checked out items"
              title="Checked out items"
            >
              <ArchiveBoxArrowDownIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
            </Link>
            <Link
              to="/members"
              className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
              aria-label="Workspace members"
              title="Workspace members"
            >
              <UserGroupIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
            </Link>
            <Link
              to="/mcp-access"
              className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
              aria-label="MCP access"
              title="MCP access"
            >
              <KeyIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
            </Link>
            {billingEnabled && (
              <button
                onClick={handleBillingClick}
                disabled={billingPending}
                className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors disabled:opacity-50"
                aria-label="Billing"
                title="Billing"
              >
                <CreditCardIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
              </button>
            )}
            <button
              onClick={toggleDarkMode}
              className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
              aria-label="Toggle dark mode"
            >
              {darkMode ? (
                <SunIcon className="h-6 w-6 text-yellow-400" />
              ) : (
                <MoonIcon className="h-6 w-6 text-gray-700" />
              )}
            </button>
            <button
              onClick={handleLogout}
              className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
              aria-label="Log out"
              title="Log out"
            >
              <ArrowRightOnRectangleIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
            </button>
          </div>
        </div>

        {/* Mobile Navigation */}
        {isMenuOpen && (
          <div className="md:hidden mt-4 pt-4 border-t dark:border-gray-700">
            <SearchBar />
            <div className="mt-3 flex items-center justify-between">
              <WorkspaceSwitcher />
              <div className="flex justify-end space-x-2">
                <Link
                  to="/checked-out"
                  className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
                  aria-label="Checked out items"
                >
                  <ArchiveBoxArrowDownIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
                </Link>
                <Link
                  to="/members"
                  className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
                  aria-label="Workspace members"
                >
                  <UserGroupIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
                </Link>
                <Link
                  to="/mcp-access"
                  className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
                  aria-label="MCP access"
                >
                  <KeyIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
                </Link>
                {billingEnabled && (
                  <button
                    onClick={handleBillingClick}
                    disabled={billingPending}
                    className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors disabled:opacity-50"
                    aria-label="Billing"
                  >
                    <CreditCardIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
                  </button>
                )}
                <button
                  onClick={toggleDarkMode}
                  className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
                  aria-label="Toggle dark mode"
                >
                  {darkMode ? (
                    <SunIcon className="h-6 w-6 text-yellow-400" />
                  ) : (
                    <MoonIcon className="h-6 w-6 text-gray-700" />
                  )}
                </button>
                <button
                  onClick={handleLogout}
                  className="p-2 rounded-full hover:bg-gray-100 dark:hover:bg-gray-700 transition-colors"
                  aria-label="Log out"
                >
                  <ArrowRightOnRectangleIcon className="h-6 w-6 text-gray-700 dark:text-gray-300" />
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </header>
  )
}

export default Header
