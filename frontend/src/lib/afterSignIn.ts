// The page someone was on when they had to sign in or register: a claim link,
// a scanned label, the link for borrowers, an app asking for access, or the
// way to billing. Kept in sessionStorage, not the URL, so it survives GitHub's
// round trip and a crafted link can't choose where sign-in leads.
const KEY = 'afterSignIn';
const ALLOWED = /^\/([pi]\/\d{1,10}|join\/[\w-]{1,64}|claim\/\d+\.[0-9a-f]{64}|connect\?request=[\w.-]{1,9000}|billing(\?plan=[\w-]{1,40})?)$/;

export const rememberDestination = (path: string) => sessionStorage.setItem(KEY, path);
export const forgetDestination = () => sessionStorage.removeItem(KEY);

export const pathAfterSignIn = () => {
  const path = sessionStorage.getItem(KEY);
  return path && ALLOWED.test(path) ? path : '/';
};
