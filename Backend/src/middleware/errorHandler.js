/**
 * Global Express error-handling middleware.
 * Captures and formats all server errors consistently without leaking internal stack/SQL details in production.
 */
const errorHandler = (err, req, res, next) => {
  console.error("Error:", err);

  const isDev = process.env.NODE_ENV === "development";
  let statusCode = err.statusCode || 500;
  let message = statusCode >= 500 && !isDev ? "Internal Server Error" : err.message || "Internal Server Error";

  // Handle common PostgreSQL error codes
  if (err.code === "23505") {
    statusCode = 409;
    message = "Duplicate entry. Record already exists.";
  } else if (err.code === "23503") {
    statusCode = 400;
    message = "Foreign key constraint violation.";
  } else if (err.code === "23502") {
    statusCode = 400;
    message = "Required field missing.";
  } else if (err.code === "23514") {
    statusCode = 400;
    message = "Record failed database integrity constraint.";
  }

  if (err.name === "ValidationError") {
    statusCode = 400;
    message = Object.values(err.errors)
      .map((e) => e.message)
      .join(", ");
  }

  res.status(statusCode).json({
    error: message,
    ...(isDev && { detail: err.detail || err.message, stack: err.stack }),
  });
};

export default errorHandler;
