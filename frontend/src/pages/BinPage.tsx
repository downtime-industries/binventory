import { useParams, Link } from 'react-router-dom';
import { useLocationById } from '../hooks/useLocationDetail';
import ItemList from '../components/items/ItemList';
import { ChevronRightIcon } from '@heroicons/react/24/solid';

const BinPage = () => {
  const { id } = useParams<{ id: string }>();
  const binId = id ? Number(id) : undefined;
  const { data, isLoading, error } = useLocationById(binId);
  const area = data?.breadcrumb.area;
  const container = data?.breadcrumb.container;

  return (
    <div>
      {/* Breadcrumb */}
      <div className="mb-6">
        <nav className="flex items-center flex-wrap text-sm font-medium">
          <Link to="/" className="text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-100">
            Home
          </Link>
          <ChevronRightIcon className="w-4 h-4 mx-2 text-gray-400" />

          {area && (
            <>
              <Link
                to={`/areas/${area.id}`}
                className="text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-100"
              >
                {area.name}
              </Link>
              <ChevronRightIcon className="w-4 h-4 mx-2 text-gray-400" />
            </>
          )}

          {container && (
            <>
              <Link
                to={`/containers/${container.id}`}
                className="text-gray-500 dark:text-gray-400 hover:text-gray-900 dark:hover:text-gray-100"
              >
                {container.name}
              </Link>
              <ChevronRightIcon className="w-4 h-4 mx-2 text-gray-400" />
            </>
          )}

          <span className="text-gray-900 dark:text-white">Bin: {data?.name ?? '...'}</span>
        </nav>
      </div>

      <div className="mb-8">
        <h1 className="text-2xl font-bold flex items-center">
          <span className="inline-block w-3 h-3 rounded-full bg-yellow-500 mr-2"></span>
          {data?.name}
        </h1>

        {isLoading ? (
          <div className="animate-pulse mt-4">
            <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-1/4 mb-2"></div>
            <div className="h-4 bg-gray-200 dark:bg-gray-700 rounded w-1/3"></div>
          </div>
        ) : error ? (
          <div className="mt-4 text-red-600 dark:text-red-400">
            Failed to load bin details
          </div>
        ) : data ? (
          <div className="mt-4 grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-white dark:bg-gray-800 rounded-lg p-4 shadow">
              <h3 className="text-lg font-medium text-gray-900 dark:text-white">
                Items
              </h3>
              <p className="text-3xl font-bold">{data.item_count}</p>
            </div>

            <div className="bg-white dark:bg-gray-800 rounded-lg p-4 shadow">
              <h3 className="text-lg font-medium text-gray-900 dark:text-white">
                Total Quantity
              </h3>
              <p className="text-3xl font-bold">{data.total_quantity}</p>
            </div>
          </div>
        ) : null}
      </div>

      {/* Location Info */}
      {!isLoading && !error && data && (area || container) && (
        <div className="mb-8">
          <h2 className="text-lg font-semibold mb-2">Location</h2>
          <div className="bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-lg p-4">
            <div className="space-y-2">
              {area && (
                <Link
                  to={`/areas/${area.id}`}
                  className="flex items-center text-blue-700 dark:text-blue-300 hover:underline"
                >
                  <span className="inline-block w-2 h-2 rounded-full bg-blue-500 mr-2"></span>
                  Area: {area.name}
                </Link>
              )}

              {container && (
                <Link
                  to={`/containers/${container.id}`}
                  className="flex items-center text-green-700 dark:text-green-300 hover:underline"
                >
                  <span className="inline-block w-2 h-2 rounded-full bg-green-500 mr-2"></span>
                  Container: {container.name}
                </Link>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Items Section */}
      <div>
        <h2 className="text-xl font-semibold mb-4">Items</h2>

        <ItemList
          items={data?.items || []}
          isLoading={isLoading}
          error={error}
          totalItems={data?.items?.length || 0}
          currentPage={1}
          itemsPerPage={100}
          onPageChange={() => {}}
        />
      </div>
    </div>
  );
};

export default BinPage;
