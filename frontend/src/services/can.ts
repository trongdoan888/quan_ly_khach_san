export const can = (user: { role: string; permissions?: Record<string, boolean[]> } | null, module: string, write = false) =>
  user?.role === 'admin' || !!user?.permissions?.[module]?.[write ? 1 : 0];
