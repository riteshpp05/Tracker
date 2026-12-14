import "dotenv/config";
import pkg from "pg";
import { isDemoMode } from "./auth.js";
const { Pool, types } = pkg;

// Force Postgres to return dates as strings (YYYY-MM-DD)
// Type ID 1082 corresponds to DATE type in Postgres.
types.setTypeParser(1082, (stringValue) => {
  return stringValue;
});

// Clean and sanitize connection string (trim whitespace, accidental quotes, or channel_binding/sslmode params)
let rawConnectionString = (
  process.env.DATABASE_URL ||
  process.env.POSTGRES_URL ||
  process.env.POSTGRES_PRISMA_URL ||
  ""
)
  .trim()
  .replace(/^["']|["']$/g, "");

// Strip sslmode and channel_binding so pg-connection-string does not wipe out rejectUnauthorized: false
const connectionString = rawConnectionString
  ? rawConnectionString
      .replace(/[?&](sslmode|channel_binding)=[^&]+/g, "")
      .replace(/[?&]$/, "")
  : null;

const isLocalhost = (str) =>
  !str || str.includes("localhost") || str.includes("127.0.0.1");

const poolConfig = connectionString
  ? {
      connectionString,
      ssl: isLocalhost(connectionString) ? false : { rejectUnauthorized: false },
      max: process.env.VERCEL ? 3 : 15,
      idleTimeoutMillis: 15000,
      connectionTimeoutMillis: 3500, // Quick failover so serverless lambdas don't hang
      statement_timeout: 4000,
    }
  : {
      user: process.env.DB_USER,
      host: process.env.DB_HOST,
      database: process.env.DB_NAME,
      password: process.env.DB_PASSWORD,
      port: process.env.DB_PORT || 5432,
      ssl:
        process.env.DB_SSL === "true"
          ? { rejectUnauthorized: false }
          : false,
      max: process.env.VERCEL ? 3 : 15,
      idleTimeoutMillis: 15000,
      connectionTimeoutMillis: 3500,
      statement_timeout: 4000,
    };

const hasExplicitDbConfig = Boolean(
  connectionString || (process.env.DB_HOST && process.env.DB_NAME)
);

const pool = new Pool(poolConfig);

// Short cooldown circuit breaker when Postgres is sleeping/unreachable so
// middleware and concurrent requests fail fast to demo fallbacks instead of queuing timeouts.
const DB_COOLDOWN_MS = 15000;
let dbCooldownUntil = 0;

const TRANSIENT_DB_CODES = new Set([
  "ETIMEDOUT",
  "ECONNREFUSED",
  "ENOTFOUND",
  "EHOSTUNREACH",
  "ECONNRESET",
  "57P01",
  "57P02",
  "57P03",
  "08001",
  "08006",
]);

export function isTransientDbError(err) {
  if (!err) return false;
  if (TRANSIENT_DB_CODES.has(err.code)) return true;
  if (Array.isArray(err.errors) && err.errors.some(isTransientDbError)) return true;
  const msg = String(err.message || "").toLowerCase();
  return (
    msg.includes("timeout") ||
    msg.includes("connection terminated") ||
    msg.includes("econnrefused") ||
    msg.includes("enotfound") ||
    msg.includes("terminating connection") ||
    msg.includes("client password must be a string")
  );
}

export function isDbCoolingDown() {
  if (!hasExplicitDbConfig && isDemoMode()) {
    return true;
  }
  return Date.now() < dbCooldownUntil;
}

export function markDbFailure(err) {
  if (isTransientDbError(err)) {
    dbCooldownUntil = Date.now() + DB_COOLDOWN_MS;
  }
}

export function markDbSuccess() {
  dbCooldownUntil = 0;
}

// Database connection events
pool.on("connect", () => {
  markDbSuccess();
  if (process.env.NODE_ENV !== "test") {
    console.log("[Database] Client connected to pool");
  }
});

pool.on("error", (err) => {
  markDbFailure(err);
  console.error("[Database] Unexpected client error:", err.message);
  // Do not exit in serverless/production to allow lambdas to recover
  if (!process.env.VERCEL && process.env.NODE_ENV !== "production") {
    // optional debug in local
  }
});

export default pool;
