// Frontend/src/services/payrollService.js
import api from "./api";

export const payrollService = {
  // 1. Components & Structures
  async getComponents() {
    const res = await api.get("/payroll/components");
    return res.data;
  },

  async getStructures() {
    const res = await api.get("/payroll/structures");
    return res.data;
  },

  async createStructure(data) {
    const res = await api.post("/payroll/structures", data);
    return res.data;
  },

  // 2. Employee Compensation & Statutory Banking
  async getAssignments() {
    const res = await api.get("/payroll/assignments");
    return res.data;
  },

  async createAssignment(data) {
    const res = await api.post("/payroll/assignments", data);
    return res.data;
  },

  async updateEmployeeStatutoryBanking(employeeId, data) {
    const res = await api.put(`/payroll/employees/${employeeId}/statutory-banking`, data);
    return res.data;
  },

  // 3. Monthly Payroll Runs
  async checkReadiness(month, year) {
    const res = await api.get(`/payroll/readiness?month=${month}&year=${year}`);
    return res.data;
  },

  async calculateDraftRun(month, year) {
    const res = await api.post("/payroll/runs/draft", { month, year });
    return res.data;
  },

  async getPayrollRuns() {
    const res = await api.get("/payroll/runs");
    return res.data;
  },

  async getPayrollRunById(id) {
    const res = await api.get(`/payroll/runs/${id}`);
    return res.data;
  },

  async rejectPayrollRun(id, rejectionReason) {
    const res = await api.post(`/payroll/runs/${id}/reject`, { rejectionReason });
    return res.data;
  },

  async submitPayrollRun(id) {
    const res = await api.post(`/payroll/runs/${id}/submit`);
    return res.data;
  },

  async approvePayrollRun(id, approvalNotes) {
    const res = await api.post(`/payroll/runs/${id}/approve`, { approvalNotes });
    return res.data;
  },

  async finalizePayrollRun(id) {
    const res = await api.post(`/payroll/runs/${id}/finalize`);
    return res.data;
  },

  async recordPayment(id, data) {
    const res = await api.post(`/payroll/runs/${id}/record-payment`, data);
    return res.data;
  },

  // 4. Payslips & Bank Payment Export
  async getSalarySlip(id) {
    const res = await api.get(`/payroll/slips/${id}`);
    return res.data;
  },

  async downloadBankExport(runId, filename = "salary_payment.csv") {
    const res = await api.get(`/payroll/runs/${runId}/bank-export`, {
      responseType: "blob",
    });
    const url = window.URL.createObjectURL(new Blob([res.data]));
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => window.URL.revokeObjectURL(url), 2000);
  },

  async getStatutoryReports(month, year) {
    const res = await api.get(`/payroll/reports/statutory?month=${month}&year=${year}`);
    return res.data;
  },

  // 6. CTC Breakup Calculator & Reconciliation Engine
  async calculateCtcBreakup(params) {
    const res = await api.post("/payroll/calculate-ctc-breakup", params);
    return res.data;
  },

  async reconcileCtc(params) {
    const res = await api.post("/payroll/reconcile-ctc", params);
    return res.data;
  },

  // 7. Payroll Pilot Comparison (Kredily Shadow Run)
  async pilotCompareKredily(data) {
    const res = await api.post("/payroll/pilot/kredily-compare", data);
    return res.data;
  },

  // 8. Location Policy Manager & Multi-Branch CTC Matching Engine
  async getLocationPolicies(includeInactive = false) {
    const res = await api.get(`/payroll/location-policies${includeInactive ? "?includeInactive=true" : ""}`);
    return res.data;
  },

  async getLocationPolicy(id) {
    const res = await api.get(`/payroll/location-policies/${id}`);
    return res.data;
  },

  async createLocationPolicy(data) {
    const res = await api.post("/payroll/location-policies", data);
    return res.data;
  },

  async updateLocationPolicy(id, data) {
    const res = await api.put(`/payroll/location-policies/${id}`, data);
    return res.data;
  },

  async deleteLocationPolicy(id) {
    const res = await api.delete(`/payroll/location-policies/${id}`);
    return res.data;
  },

  async getLocationPolicyHistory(id) {
    const res = await api.get(`/payroll/location-policies/${id}/history`);
    return res.data;
  },

  async assignLocationPolicy(id, employeeIds) {
    const res = await api.post(`/payroll/location-policies/${id}/assign-employees`, { employeeIds });
    return res.data;
  },

  async simulateCtc(params, config = {}) {
    const res = await api.post("/payroll/location-policies/simulate", params, config);
    return res.data;
  },

  // 9. Bulk Import & Staging (300+ Employee Multi-Branch Onboarding)
  async downloadBulkImportTemplate(filename = "payroll_bulk_import_template.csv") {
    const res = await api.get("/payroll/bulk-import/template", {
      responseType: "blob",
    });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => window.URL.revokeObjectURL(url), 2000);
  },

  async previewBulkImport(fileData) {
    const res = await api.post("/payroll/bulk-import/preview", fileData, {
      headers: { "Content-Type": "application/octet-stream" },
    });
    return res.data;
  },

  async executeBulkImport(fileData, force = false) {
    const res = await api.post(`/payroll/bulk-import${force ? "?force=true" : ""}`, fileData, {
      headers: { "Content-Type": "application/octet-stream" },
    });
    return res.data;
  },

  async getStagedImports(status = null, limit = 100, offset = 0) {
    const params = new URLSearchParams({ limit, offset });
    if (status) params.append("status", status);
    const res = await api.get(`/payroll/bulk-import/staging?${params.toString()}`);
    return res.data;
  },

  async promoteStagedImports(stagingIds = null, roleName = "EMPLOYEE") {
    const res = await api.post("/payroll/bulk-import/promote", { stagingIds, roleName });
    return res.data;
  },

  // 5. Employee Self-Service
  async getMySalarySlips() {
    const res = await api.get("/payroll/my-slips");
    return res.data;
  },
};

export default payrollService;
