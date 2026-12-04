/** Mirrors `app.modules.health.schemas.HealthResponse` in the backend. */
export interface HealthResponse {
  status: "ok" | "degraded";
  app: string;
  version: string;
  environment: string;
  database: "ok" | "unavailable";
}
