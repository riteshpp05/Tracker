import "dotenv/config";
import express from "express";
import cors from "cors";
import helmet from "helmet";
import morgan from "morgan";
import compression from "compression";
import cookieParser from "cookie-parser";
import path from "path";
import fs from "fs";
import { fileURLToPath } from "url";

// Import custom middleware & routes
import pool from "./config/database.js";
import routes from "./routes/index.js";
import emailRoutes from "./routes/emailRoutes.js";
import errorHandler from "./middleware/errorHandler.js";
import { getJwtSecrets, isDemoMode } from "./config/auth.js";
import { initEmailCrons } from "./controllers/emailController.js";
import { initDbBackupCron } from "./controllers/dbBackup.js";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const app = express();
app.set("trust proxy", 1);

const PORT = process.env.PORT || 5000;

if (process.env.NODE_ENV === "production" && !isDemoMode()) {
  getJwtSecrets(); // Fail fast on startup if JWT secrets are missing or identical
} else if (isDemoMode()) {
  console.warn("[Server] DEMO_MODE=true is active. Demo credentials and fallbacks are enabled.");
}

// Security middleware
app.use(
  helmet({
    contentSecurityPolicy: false,
    crossOriginResourcePolicy: { policy: "cross-origin" },
  })
);

// Explicit CORS allowlist supporting local dev, configured FRONTEND_URL / CORS_ORIGINS, and optional Vercel previews
const allowedOrigins = new Set(
  [
    process.env.FRONTEND_URL,
    ...(process.env.CORS_ORIGINS || "").split(","),
    process.env.VERCEL_URL ? `https://${process.env.VERCEL_URL}` : null,
    process.env.VERCEL_BRANCH_URL ? `https://${process.env.VERCEL_BRANCH_URL}` : null,
    process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : null,
    "http://localhost:3000",
    "http://localhost:5173",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:5173",
  ]
    .map((o) => (o || "").trim().replace(/\/$/, ""))
    .filter(Boolean)
);

const corsOptions = {
  origin(origin, callback) {
    if (!origin) return callback(null, true);
    const normalized = origin.trim().replace(/\/$/, "");
    if (allowedOrigins.has(normalized)) {
      return callback(null, true);
    }
    if (
      process.env.ALLOW_VERCEL_PREVIEWS === "true" &&
      /^https:\/\/[a-z0-9-]+\.vercel\.app$/i.test(normalized)
    ) {
      return callback(null, true);
    }
    return callback(new Error(`Origin ${origin} not allowed by CORS`));
  },
  credentials: true,
  methods: ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
  allowedHeaders: [
    "Content-Type",
    "Authorization",
    "X-Requested-With",
    "Accept",
    "Origin",
  ],
};

app.use(cors(corsOptions));
app.options("*", cors(corsOptions));

// No-Cache headers for dynamic data
app.use((req, res, next) => {
  if (
    req.path.startsWith("/assets/") ||
    req.path.startsWith("/uploads/") ||
    req.path.match(/\.(js|css|png|jpg|jpeg|gif|ico|svg|woff2)$/)
  ) {
    next();
  } else {
    res.set("Cache-Control", "no-store, no-cache, must-revalidate, proxy-revalidate");
    res.set("Pragma", "no-cache");
    res.set("Expires", "0");
    next();
  }
});

// Body parsers
app.use(express.json({ limit: "15mb" }));
app.use(express.urlencoded({ extended: true, limit: "15mb" }));
app.use(cookieParser());
app.use(compression());

// Request logging
if (process.env.NODE_ENV === "development") {
  app.use(morgan("dev"));
} else {
  app.use(morgan("combined"));
}

// Health check endpoint with live database probe
app.get(["/health", "/api/health"], async (req, res) => {
  let dbConnected = false;
  let dbError = null;
  try {
    await pool.query("SELECT 1");
    dbConnected = true;
  } catch (e) {
    dbError = e.message;
  }

  res.json({
    status: "OK",
    service: "Shende Industries Enterprise API",
    version: "1.0.0",
    database: {
      connected: dbConnected,
      mode: dbConnected ? "LIVE_DATABASE" : isDemoMode() ? "DEMO_FALLBACK_ACTIVE" : "DATABASE_UNAVAILABLE",
      hasDatabaseUrl: Boolean(process.env.DATABASE_URL || process.env.POSTGRES_URL),
      ...(dbError && process.env.NODE_ENV === "development" && { error: dbError }),
    },
    timestamp: new Date().toISOString(),
  });
});

// Uploads directory static serving
const uploadsPath = path.join(__dirname, "../uploads");
if (!process.env.VERCEL && !process.env.AWS_LAMBDA_FUNCTION_NAME) {
  try {
    if (!fs.existsSync(uploadsPath)) {
      fs.mkdirSync(uploadsPath, { recursive: true });
    }
  } catch (err) {
    console.warn("[Server] Uploads directory skipped (read-only filesystem):", err.message);
  }
}
app.use("/uploads", express.static(uploadsPath));

// API routes — support /api, /api/v1, and root / (in case Vercel service strips /api prefix)
app.use("/api", routes);
app.use("/api/v1", routes);
app.use("/api/email", emailRoutes);
app.use("/email", emailRoutes);
app.use("/", routes);

// Production Static Serving
if (process.env.NODE_ENV === "production") {
  const reactBuildPath = path.join(__dirname, "../../Frontend/dist");
  const indexPath = path.join(reactBuildPath, "index.html");

  if (fs.existsSync(indexPath)) {
    app.use(express.static(reactBuildPath));
    app.get("*", (req, res) => {
      res.sendFile(indexPath);
    });
  } else {
    app.get("/", (req, res) => {
      res.json({
        status: "OK",
        service: "Shende Industries Backend API",
        message: "API server is running.",
        frontendUrl: process.env.FRONTEND_URL || "http://localhost:3000",
      });
    });
  }
}

// Global error handler
app.use(errorHandler);

// Background cron initializations (only in standalone persistent servers, not in Vercel serverless or test)
if (!process.env.VERCEL && process.env.NODE_ENV !== "test") {
  initEmailCrons();
  initDbBackupCron();
}

// Start server (only if run directly or not running in Vercel serverless or test environment)
if (!process.env.VERCEL && process.env.NODE_ENV !== "test") {
  app.listen(PORT, "0.0.0.0", () => {
    console.log(`[Server] Enterprise Portal API server listening on port ${PORT} [${process.env.NODE_ENV || "development"}]`);
  });
}

export default app;
