import { useQuery } from 'react-query';
import { adminAPI } from '../api/api';
import AdminTable, { Column } from '../components/admin/AdminTable';
import DailyChart from '../components/admin/DailyChart';
import { Card, CardHeader, ErrorState, PageHeader, Readouts, Skeleton, SkeletonRows } from '../components/ui';
import { byteUnit, formatAgo, formatBytes, formatDate, formatNumber } from '../lib/format';
import type { AdminOverview, AdminUser, AdminWorkspace } from '../types';

const USER_COLUMNS: Column<AdminUser>[] = [
  { label: 'account', cell: (user) => <span className="text-base font-medium">{user.email ?? user.username}</span> },
  { label: 'signs in with', cell: (user) => user.sign_in },
  { label: 'workspaces', right: true, cell: (user) => formatNumber(user.workspace_count) },
  { label: 'joined', right: true, cell: (user) => formatDate(user.created_at) },
];

const WORKSPACE_COLUMNS: Column<AdminWorkspace>[] = [
  {
    label: 'workspace',
    cell: (workspace) => (
      <>
        <span className="text-base font-medium">{workspace.name}</span>
        {workspace.expires_at && (
          <span className="block text-green-ink">unclaimed, expires {formatDate(workspace.expires_at)}</span>
        )}
      </>
    ),
  },
  { label: 'owner', wide: true, cell: (workspace) => workspace.owner ?? <span className="text-muted">nobody</span> },
  { label: 'plan', cell: (workspace) => workspace.plan_name },
  { label: 'members', right: true, cell: (workspace) => formatNumber(workspace.member_count) },
  { label: 'items', right: true, cell: (workspace) => formatNumber(workspace.item_count) },
  { label: 'photos', right: true, cell: (workspace) => formatBytes(workspace.storage_bytes) },
  { label: 'created', right: true, cell: (workspace) => formatDate(workspace.created_at) },
  { label: 'last active', right: true, cell: (workspace) => formatAgo(workspace.last_activity_at) },
];

const AgentFunnel = ({ data }: { data: AdminOverview }) => {
  const rows = [
    { label: 'started by an agent', value: data.agent_periods.map((p) => formatNumber(p.keyless_starts)) },
    { label: 'claimed by a person', value: data.agent_periods.map((p) => formatNumber(p.claims)) },
    { label: 'expired unclaimed', value: data.agent_periods.map((p) => formatNumber(p.expired)) },
    {
      label: 'claim rate',
      hint: 'of those started in the period',
      value: data.agent_periods.map((p) => (p.claim_rate === null ? 'none yet' : `${Math.round(p.claim_rate * 100)}%`)),
    },
  ];
  return (
    <div className="grid lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <table className="w-full self-start">
        <thead>
          <tr className="border-b text-label text-muted">
            <th className="px-5 py-2.5 text-left font-normal">
              <span className="sr-only">step</span>
            </th>
            {data.agent_periods.map((p) => (
              <th key={p.days} className="whitespace-nowrap py-2.5 pr-5 text-right font-normal">
                {p.days} days
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map(({ label, hint, value }) => (
            <tr key={label}>
              <th className="px-5 py-3 text-left font-normal">
                {label}
                {hint && <span className="block text-label text-muted">{hint}</span>}
              </th>
              {value.map((v, i) => (
                <td key={i} className="whitespace-nowrap py-3 pr-5 text-right text-title font-light">
                  {v}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="border-t px-5 py-4 lg:border-l lg:border-t-0">
        <p className="text-label text-muted">waiting to be claimed now</p>
        <p className="text-title font-light">{formatNumber(data.unclaimed_count)}</p>
        <p className="mt-5 text-label text-muted">most used agents, 30 days</p>
        {data.agent_clients.length === 0 ? (
          <p className="mt-1 text-sm">None yet.</p>
        ) : (
          <ol className="mt-1">
            {data.agent_clients.map((client) => (
              <li key={client.name ?? ''} className="flex justify-between gap-4 py-1">
                <span className="min-w-0 truncate">{client.name ?? <span className="text-muted">didn't say</span>}</span>
                <span>{formatNumber(client.keyless_starts)}</span>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  );
};

const AdminPage = () => {
  const { data, isError, refetch } = useQuery('admin-overview', adminAPI.getOverview);
  const newThisWeek = data?.days.slice(-7).reduce((sum, day) => sum + day.signups, 0);
  const storageUnit = byteUnit(data?.storage_bytes ?? 0);

  return (
    <>
      <PageHeader title="admin" description="Everyone using this site. Counts only: what people store stays private." />

      {isError ? (
        <Card>
          <ErrorState what="the site's totals" onRetry={() => refetch()} />
        </Card>
      ) : (
        <>
          <Readouts
            readouts={[
              {
                label: 'users',
                value: data && formatNumber(data.user_count),
                hint: data && `${formatNumber(newThisWeek ?? 0)} new in 7 days`,
              },
              { label: 'workspaces', value: data && formatNumber(data.workspace_count) },
              { label: 'items', value: data && formatNumber(data.item_count) },
              {
                label: `photos, ${storageUnit.name}`,
                value: data && formatNumber(Number((data.storage_bytes / storageUnit.size).toFixed(1))),
              },
            ]}
          />

          <Card className="mt-4">
            <CardHeader title="started by agents" />
            {data ? <AgentFunnel data={data} /> : <SkeletonRows />}
          </Card>

          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            {data ? (
              <>
                <DailyChart
                  title="signups"
                  note="New accounts a day, last 30 days (UTC)."
                  noun="signup"
                  points={data.days.map((day) => ({ date: day.date, value: day.signups }))}
                />
                <DailyChart
                  title="active workspaces"
                  note="Changed something that day (UTC). Older days read low, as only an item's latest change is kept."
                  noun="workspace"
                  points={data.days.map((day) => ({ date: day.date, value: day.active_workspaces }))}
                />
              </>
            ) : (
              <>
                <Skeleton className="h-72" />
                <Skeleton className="h-72" />
              </>
            )}
          </div>
        </>
      )}

      <div className="mt-4 space-y-4">
        <AdminTable
          title="users"
          searchLabel="find a user by email or name"
          template="lg:grid-cols-[minmax(0,1fr)_120px_96px_120px]"
          columns={USER_COLUMNS}
          load={adminAPI.listUsers}
        />
        <AdminTable
          title="workspaces"
          searchLabel="find a workspace by name or owner"
          template="lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1.2fr)_84px_60px_52px_64px_100px_100px]"
          columns={WORKSPACE_COLUMNS}
          load={adminAPI.listWorkspaces}
        />
      </div>
    </>
  );
};

export default AdminPage;
