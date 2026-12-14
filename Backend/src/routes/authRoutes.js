import express from "express";
import * as authController from "../controllers/authController.js";
import { authenticateToken } from "../middleware/authMiddleware.js";

const router = express.Router();

// Public routes (no auth)
router.post("/login", authController.login);
router.post("/refresh", authController.refreshToken);
router.post("/refresh-token", authController.refreshToken);

// Protected routes (require auth)
router.get("/me", authenticateToken, authController.getCurrentUser);
router.post("/logout", authenticateToken, authController.logout);
router.post("/change-password", authenticateToken, authController.changePassword);

export default router;
