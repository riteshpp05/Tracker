import express from "express";
import {
  getCompanyInfo,
  getPublicJobs,
  getPublicJobDetail,
  submitJobApplication,
  submitContactInquiry,
  getPublicCareersJobs,
  getPublicCareersJobDetail,
  submitPublicCareersApplication,
  trackPublicCareersApplication,
} from "../controllers/publicController.js";

const router = express.Router();

// Lightweight IP rate limiter for unauthenticated public submission endpoints
const publicPostHits = new Map();
const PUBLIC_WINDOW_MS = 15 * 60 * 1000;
const PUBLIC_MAX_HITS = 25;

function publicRateLimit(req, res, next) {
  const ip = req.ip || req.socket?.remoteAddress || "unknown";
  const now = Date.now();
  const timestamps = (publicPostHits.get(ip) || []).filter((t) => now - t < PUBLIC_WINDOW_MS);
  if (timestamps.length >= PUBLIC_MAX_HITS) {
    return res.status(429).json({
      success: false,
      error: "Too many submissions from this IP. Please try again later.",
    });
  }
  timestamps.push(now);
  publicPostHits.set(ip, timestamps);
  if (publicPostHits.size > 1000) {
    for (const [key, list] of publicPostHits.entries()) {
      if (list.every((t) => now - t >= PUBLIC_WINDOW_MS)) publicPostHits.delete(key);
    }
  }
  return next();
}

router.get("/company-info", getCompanyInfo);
router.get("/jobs", getPublicJobs);
router.get("/jobs/:slug", getPublicJobDetail);
router.post("/applications", publicRateLimit, submitJobApplication);
router.post("/contact", publicRateLimit, submitContactInquiry);

// Section 3.2: Dedicated Public Careers ATS Endpoints
router.get("/careers/jobs", getPublicCareersJobs);
router.get("/careers/jobs/:id", getPublicCareersJobDetail);
router.post("/careers/apply", publicRateLimit, submitPublicCareersApplication);
router.get("/careers/track/:trackingCode", trackPublicCareersApplication);

export default router;
