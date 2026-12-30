import { ReactNode } from 'react';
import { Link } from 'react-router-dom';

export interface Crumb {
  label: string;
  to: string;
}

interface PageHeaderProps {
  title: ReactNode;
  crumbs?: Crumb[];
  description?: ReactNode;
  action?: ReactNode;
}

const PageHeader = ({ title, crumbs, description, action }: PageHeaderProps) => (
  <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
    <div className="min-w-0">
      {crumbs && crumbs.length > 0 && (
        <nav aria-label="Breadcrumb" className="mb-2">
          <ol className="flex flex-wrap items-center gap-x-2 text-sm text-muted">
            {crumbs.map((crumb) => (
              <li key={crumb.to} className="flex items-center gap-2">
                <Link to={crumb.to} className="py-1 hover:text-blue-ink">
                  {crumb.label}
                </Link>
                <span aria-hidden>/</span>
              </li>
            ))}
          </ol>
        </nav>
      )}
      <h1 className="break-words text-page font-light">{title}</h1>
      {description && <p className="mt-2 max-w-prose text-muted">{description}</p>}
    </div>
    {action}
  </header>
);

export default PageHeader;
