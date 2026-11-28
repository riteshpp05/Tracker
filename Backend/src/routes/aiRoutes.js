// Backend/src/routes/aiRoutes.js
import express from "express";
import aiGatewayService from "../services/aiGatewayService.js";
import { authenticateToken, authorizeRoles } from "../middleware/authMiddleware.js";

const router = express.Router();

router.use(authenticateToken);

// Check live Neon AI Gateway reachability & enabled catalog models
router.get("/status", async (req, res) => {
  try {
    const status = await aiGatewayService.getStatusAndModels();
    res.json({ success: true, data: status });
  } catch (err) {
    res.status(502).json({
      success: false,
      error: "Failed to reach Neon AI Gateway",
      detail: err.message,
    });
  }
});

// List available models from the branch AI Gateway endpoint
router.get("/models", async (req, res) => {
  try {
    const status = await aiGatewayService.getStatusAndModels();
    res.json({ success: true, data: status });
  } catch (err) {
    res.status(502).json({
      success: false,
      error: "Failed to fetch models from Neon AI Gateway",
      detail: err.message,
    });
  }
});

// Generate statutory / payroll insights via Neon AI Gateway
router.post(
  "/payroll-insights",
  authorizeRoles(["ADMIN", "HR", "MANAGER"]),
  async (req, res) => {
    const { prompt, context, model } = req.body || {};
    if (!prompt || typeof prompt !== "string" || !prompt.trim()) {
      return res.status(400).json({ success: false, error: "prompt is required" });
    }

    try {
      const result = await aiGatewayService.generatePayrollInsights({
        prompt: prompt.trim(),
        context: typeof context === "string" ? context : "",
        model: typeof model === "string" && model.trim() ? model.trim() : null,
      });
      res.json({ success: true, data: result });
    } catch (err) {
      const statusCode = err.statusCode || 502;
      res.status(statusCode).json({
        success: false,
        error: err.message,
        ...(err.details ? { details: err.details } : {}),
      });
    }
  }
);

export default router;
