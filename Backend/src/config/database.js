import dotenv from "dotenv";
import path from "path";
import { fileURLToPath } from "url";
import pkg from "pg";
import { attachDatabasePool } from "@vercel/functions";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootEnvPath = path.resolve(__dirname, "../../../.env");
const backendEnvPath = path.resolve(__dirname, "../../.env");

// Load root .env first (Neon CLI writes here when .env exists at project root),
// then allow Backend/.env to fill any remaining unset variables without clobbering root values.
dotenv.config({ path: rootEnvPath });
dotenv.config({ path: backendEnvPath });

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
      connectionTimeoutMillis: 5000,
      statement_timeout: 10000,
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
      connectionTimeoutMillis: 5000,
      statement_timeout: 10000,
    };

const pool = new Pool(poolConfig);

// Ensure idle connections are safely released before Vercel Fluid Compute suspends
attachDatabasePool(pool);

// Database connection events
pool.on("connect", () => {
  if (process.env.NODE_ENV !== "test") {
    console.log("[Database] Client connected to pool");
  }
});

pool.on("error", (err) => {
  console.error("[Database] Unexpected client error:", err.message);
});

export default pool;
