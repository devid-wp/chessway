/**
 * The browser always talks to the backend through the Next.js `/api` proxy
 * (see next.config.ts), so the client needs no backend URL and no CORS.
 */
export const API_BASE_PATH = "/api/v1";
