// FastAPI puts a readable message in `detail` for errors we raise ourselves,
// but a list of objects there for request-validation failures.
export const errorMessage = (err: any, fallback: string): string => {
  const detail = err?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && typeof detail[0]?.msg === 'string') {
    return detail[0].msg.replace(/^Value error, /, '');
  }
  return fallback;
};
