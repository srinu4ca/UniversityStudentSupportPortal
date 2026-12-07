// One API origin for registration, pending OTP and authenticated requests.
const base = new URL((import.meta.env.VITE_API_BASE_URL || 'http://localhost:5000/api').replace(/\/+$/, '') + '/');
let mutationQueue = Promise.resolve();
export function secureFetch(input, options = {}) {
    const original = new URL(input, base);
    const marker = original.pathname.indexOf('/api/');
    if (marker < 0) throw new Error('Invalid API path');
    const target = new URL(original.pathname.slice(marker + 5) + original.search, base);
    if (target.origin !== base.origin || !target.pathname.startsWith(base.pathname)) throw new Error('Invalid API destination');
    const method = (options.method || 'GET').toUpperCase();
    const settings = {...options, credentials: 'include', cache: 'no-store', redirect: 'error'};
    if (['GET', 'HEAD', 'OPTIONS'].includes(method)) return fetch(target, settings);
    const execute = async () => {
        const tokenResponse = await fetch(new URL('auth/csrf', base), {
            credentials: 'include', cache: 'no-store', redirect: 'error', signal: options.signal,
        });
        if (!tokenResponse.ok) return tokenResponse;
        const {csrf_token} = await tokenResponse.json();
        if (typeof csrf_token !== 'string' || !csrf_token) throw new Error('Security token unavailable');
        const headers = new Headers(options.headers);
        headers.set('X-CSRF-Token', csrf_token);
        return fetch(target, {...settings, headers});
    };
    const result = mutationQueue.then(execute);
    mutationQueue = result.catch(() => {});
    return result;
}
