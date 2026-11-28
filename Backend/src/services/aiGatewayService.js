// Backend/src/services/aiGatewayService.js

/**
 * Neon AI Gateway Service
 * Calls the OpenAI-compatible branch-scoped Neon AI Gateway (/v1/models and /v1/chat/completions)
 * using NEON_AI_GATEWAY_BASE_URL and NEON_AI_GATEWAY_TOKEN.
 */
class AiGatewayService {
  /**
   * Read validated Neon AI Gateway configuration from environment variables.
   */
  getConfig() {
    const baseUrl = (process.env.NEON_AI_GATEWAY_BASE_URL || "").trim().replace(/\/+$/, "");
    const token = (process.env.NEON_AI_GATEWAY_TOKEN || "").trim();
    return {
      configured: Boolean(baseUrl && token),
      baseUrl,
      token,
      branch: process.env.NEON_BRANCH || null,
    };
  }

  /**
   * Query the branch's live /v1/models catalog on the Neon AI Gateway.
   * Identifies servable models (enabled: true) and surfaces billing/credit state if locked.
   */
  async getStatusAndModels() {
    const { configured, baseUrl, token, branch } = this.getConfig();
    if (!configured) {
      return {
        configured: false,
        reachable: false,
        branch,
        totalModels: 0,
        enabledModels: [],
        error: "NEON_AI_GATEWAY_BASE_URL or NEON_AI_GATEWAY_TOKEN is not set",
      };
    }

    const res = await fetch(`${baseUrl}/v1/models`, {
      method: "GET",
      headers: {
        Authorization: `Bearer ${token}`,
      },
    });

    const payload = await res.json().catch(() => ({}));
    if (!res.ok) {
      return {
        configured: true,
        reachable: false,
        branch,
        status: res.status,
        error: payload?.error?.message || `Gateway returned HTTP ${res.status}`,
      };
    }

    const catalog = Array.isArray(payload.data) ? payload.data : [];
    const enabledModels = catalog.filter((m) => m.enabled === true).map((m) => m.id);
    const firstUnavailable = catalog.find((m) => m.enabled === false);

    return {
      configured: true,
      reachable: true,
      branch,
      baseUrl,
      totalModels: catalog.length,
      enabledModels,
      creditsRequired: enabledModels.length === 0,
      unavailableReason: firstUnavailable?.unavailable_reason || null,
      recoveryUrl: firstUnavailable?.recovery_url || null,
    };
  }

  /**
   * Send a payroll/HR compliance question to the Neon AI Gateway (/v1/chat/completions).
   */
  async generatePayrollInsights({ prompt, context = "", model = null }) {
    const { configured, baseUrl, token } = this.getConfig();
    if (!configured) {
      const err = new Error("Neon AI Gateway credentials are not configured");
      err.statusCode = 503;
      throw err;
    }

    let targetModel = model;
    if (!targetModel) {
      const status = await this.getStatusAndModels();
      if (status.enabledModels.length > 0) {
        targetModel = status.enabledModels[0];
      } else {
        targetModel = "gpt-5-mini";
      }
    }

    const systemMessage =
      "You are an enterprise Indian payroll and statutory compliance assistant. " +
      "Respond concisely and accurately using EPF, ESIC, Professional Tax, and Income Tax Section 192 context.";

    const userContent = context ? `${prompt}\n\nContext:\n${context}` : prompt;

    const res = await fetch(`${baseUrl}/v1/chat/completions`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model: targetModel,
        temperature: 0.2,
        messages: [
          { role: "system", content: systemMessage },
          { role: "user", content: userContent },
        ],
      }),
    });

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(
        data?.error?.message || data?.message || `Neon AI Gateway request failed (${res.status})`
      );
      err.statusCode = res.status;
      err.details = data;
      throw err;
    }

    const reply = data?.choices?.[0]?.message?.content || "";
    return {
      model: data?.model || targetModel,
      reply,
      usage: data?.usage || null,
    };
  }
}

export default new AiGatewayService();
