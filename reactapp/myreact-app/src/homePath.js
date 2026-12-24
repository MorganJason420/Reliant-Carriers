// The one place that decides where each kind of user belongs.
export function homePathFor(user) {
  if (!user) return '/login';
  return user.role === 'admin' ? '/AdminHomePage' : '/UserHomePage';
}
