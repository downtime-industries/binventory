// The claim link someone was on when they had to sign in or register. Kept in
// sessionStorage, not the URL, so it survives GitHub's round trip and a crafted
// link can't choose where sign-in leads.
const KEY = 'pendingClaim';

export const rememberClaim = (token: string) => sessionStorage.setItem(KEY, token);
export const forgetClaim = () => sessionStorage.removeItem(KEY);

export const pathAfterSignIn = () => {
  const token = sessionStorage.getItem(KEY);
  return token && /^\d+\.[0-9a-f]{64}$/.test(token) ? `/claim/${token}` : '/';
};
