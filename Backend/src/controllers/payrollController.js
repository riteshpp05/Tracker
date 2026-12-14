// Backend/src/controllers/payrollController.js
import pool from "../config/database.js";
import { isDemoMode } from "../config/auth.js";
import payrollEngine from "../services/payroll/payrollCalculationEngine.js";
import inputCollector from "../services/payroll/payrollInputCollector.js";
import validationService from "../services/payroll/payrollValidationService.js";
import statutoryRulesService from "../services/payroll/statutoryRulesService.js";
import bankExportService from "../services/payroll/bankPaymentExportService.js";
import ctcReconciliationEngine from "../services/payroll/ctcReconciliationEngine.js";
import payrollPilotService from "../services/payroll/payrollPilotService.js";
import MOCK_PAYROLL from "../services/payroll/payrollMockData.js";

/**
 * Mask a bank account number to show only the last 4 digits.
 * Returns "XXXXXXXX1234" format.
 * @param {string} accountNo
 * @returns {string}
 */
function maskBankAccount(accountNo) {
  if (!accountNo) return "";
  const acc = String(accountNo).trim();
  if (acc.length <= 4) return acc; // Very short — don't mask
  return "X".repeat(Math.max(0, acc.length - 4)) + acc.slice(-4);
}

/**
 * Apply bank account masking to a record based on the requesting user's role.
 * ADMIN and HR see full details; EMPLOYEE self-service sees masked account.
 * @param {Object} record - Object containing bank_account_no field
 * @param {Object} reqUser - JWT user from req.user
 * @returns {Object} Record with potentially masked bank_account_no
 */
function applyBankMasking(record, reqUser) {
  if (!record) return record;
  const role = reqUser?.role || "EMPLOYEE";
  if (role === "ADMIN" || role === "HR") return record; // Full access
  return {
    ...record,
    bank_account_no: maskBankAccount(record.bank_account_no),
  };
}

class PayrollController {
  // ==============================================================
  // 1. COMPONENTS & STRUCTURES MANAGEMENT
  // ==============================================================

  async getComponents(req, res) {
    try {
      const result = await pool.query(
        `SELECT * FROM payroll_components ORDER BY display_order ASC, code ASC`
      );
      if (result.rows.length === 0 && isDemoMode()) {
        return res.json({ success: true, data: MOCK_PAYROLL.components });
      }
      res.json({ success: true, data: result.rows });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] getComponents demo fallback:", err.message);
        return res.json({ success: true, data: MOCK_PAYROLL.components });
      }
      console.error("Error in getComponents:", err);
      res.status(500).json({ success: false, error: "Failed to load payroll components" });
    }
  }

  async getStructures(req, res) {
    try {
      const structuresRes = await pool.query(
        `SELECT * FROM salary_structures ORDER BY created_at DESC`
      );
      if (structuresRes.rows.length === 0) {
        return res.json({ success: true, data: isDemoMode() ? MOCK_PAYROLL.structures : [] });
      }
      const itemsRes = await pool.query(
        `SELECT ssi.*, pc.code, pc.name, pc.type, pc.depends_on_payment_days, pc.is_statutory
         FROM salary_structure_items ssi
         JOIN payroll_components pc ON pc.id = ssi.component_id
         WHERE ssi.is_active = TRUE
         ORDER BY pc.display_order ASC`
      );

      const itemsByStruct = {};
      for (const item of itemsRes.rows) {
        if (!itemsByStruct[item.structure_id]) itemsByStruct[item.structure_id] = [];
        itemsByStruct[item.structure_id].push(item);
      }

      const structures = structuresRes.rows.map((s) => ({
        ...s,
        items: itemsByStruct[s.id] || [],
      }));

      res.json({ success: true, data: structures });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] getStructures demo fallback:", err.message);
        return res.json({ success: true, data: MOCK_PAYROLL.structures });
      }
      console.error("Error in getStructures:", err);
      res.status(500).json({ success: false, error: "Failed to load salary structures" });
    }
  }

  async createStructure(req, res) {
    const { name, code, description, items = [] } = req.body || {};
    if (!name || !code) {
      return res.status(400).json({ success: false, error: "Structure name and code are required" });
    }

    const client = await pool.connect();
    try {
      await client.query("BEGIN");

      const structRes = await client.query(
        `INSERT INTO salary_structures (name, code, description)
         VALUES ($1, $2, $3) RETURNING *`,
        [name, code, description || null]
      );
      const structure = structRes.rows[0];

      for (const item of items) {
        await client.query(
          `INSERT INTO salary_structure_items (structure_id, component_id, calculation_type, percentage_or_amount, formula)
           VALUES ($1, $2, $3, $4, $5)`,
          [structure.id, item.component_id, item.calculation_type || "FIXED", item.percentage_or_amount || 0, item.formula || null]
        );
      }

      await client.query("COMMIT");
      res.status(201).json({ success: true, data: structure, message: "Salary structure created successfully" });
    } catch (err) {
      await client.query("ROLLBACK").catch(() => {});
      if (err.code === "23505") {
        return res.status(409).json({ success: false, error: "A salary structure with this name or code already exists" });
      }
      console.error("Error in createStructure:", err);
      res.status(500).json({ success: false, error: "Failed to create structure" });
    } finally {
      client.release();
    }
  }

  // ==============================================================
  // 2. EMPLOYEE COMPENSATION & ASSIGNMENTS
  // ==============================================================

  async getAssignments(req, res) {
    try {
      const result = await pool.query(
        `SELECT 
           e.employee_id,
           e.employee_code,
           e.first_name,
           e.last_name,
           e.email,
           e.role,
           ur.name AS role_name,
           e.department,
           d.name AS department_name,
           e.designation,
           e.pan_number,
           e.bank_name,
           e.bank_account_no,
           e.ifsc_code,
           e.uan_number,
           e.pf_number,
           e.esi_number,
           e.tax_regime,
           e.payment_mode,
           esa.id AS assignment_id,
           esa.structure_id,
           ss.name AS structure_name,
           ss.code AS structure_code,
           esa.base_monthly_salary,
           esa.ctc_annual,
           esa.from_date,
           esa.to_date
         FROM employees e
         LEFT JOIN user_roles ur ON ur.id = e.role
         LEFT JOIN departments d ON d.id = e.department
         LEFT JOIN LATERAL (
           SELECT * FROM employee_salary_assignments
           WHERE employee_id = e.employee_id AND is_active = TRUE
           ORDER BY from_date DESC
           LIMIT 1
         ) esa ON TRUE
         LEFT JOIN salary_structures ss ON ss.id = esa.structure_id
         WHERE e.is_active = TRUE
         ORDER BY e.employee_code ASC`
      );

      if (result.rows.length === 0) {
        return res.json({ success: true, data: isDemoMode() ? MOCK_PAYROLL.assignments : [] });
      }

      res.json({ success: true, data: result.rows });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] getAssignments demo fallback:", err.message);
        return res.json({ success: true, data: MOCK_PAYROLL.assignments });
      }
      console.error("Error in getAssignments:", err);
      res.status(500).json({ success: false, error: "Failed to load salary assignments" });
    }
  }

  async createAssignment(req, res) {
    const { employee_id, structure_id, from_date, base_monthly_salary, ctc_annual, notes } = req.body || {};

    if (!employee_id || !structure_id || !from_date || !base_monthly_salary) {
      return res.status(400).json({ success: false, error: "Employee, Structure, Effective Date, and Base Salary are required" });
    }

    const numericBase = Number(base_monthly_salary);
    const computedCtc = Number(ctc_annual) > 0 ? Number(ctc_annual) : Math.round(numericBase * 12);
    let client = null;

    try {
      client = await pool.connect();
      await client.query("BEGIN");
      await client.query(
        `UPDATE employee_salary_assignments SET is_active = FALSE WHERE employee_id = $1`,
        [employee_id]
      );

      const result = await client.query(
        `INSERT INTO employee_salary_assignments (
           employee_id, structure_id, from_date, base_monthly_salary, ctc_annual, notes, is_active, created_by
         ) VALUES ($1, $2, $3, $4, $5, $6, TRUE, $7) RETURNING *`,
        [employee_id, structure_id, from_date, numericBase, computedCtc, notes || "Salary assignment", req.user?.id || null]
      );

      await client.query("COMMIT");
      return res.status(201).json({ success: true, data: result.rows[0], message: "Salary assigned successfully" });
    } catch (dbErr) {
      if (client) await client.query("ROLLBACK").catch(() => {});
      if (dbErr.code === "23503" || dbErr.code === "22P02") {
        return res.status(400).json({ success: false, error: "Invalid employee_id, structure_id, or date format" });
      }
      if (isDemoMode()) {
        console.warn("[PayrollController] createAssignment demo fallback:", dbErr.message);
        const empIdx = MOCK_PAYROLL.assignments.findIndex((a) => a.employee_id === employee_id);
        if (empIdx !== -1) {
          MOCK_PAYROLL.assignments[empIdx].base_monthly_salary = numericBase;
          MOCK_PAYROLL.assignments[empIdx].ctc_annual = computedCtc;
          MOCK_PAYROLL.assignments[empIdx].structure_id = structure_id;
        }
        return res.status(201).json({
          success: true,
          data: {
            employee_id,
            structure_id,
            from_date,
            base_monthly_salary: numericBase,
            ctc_annual: computedCtc,
            notes,
          },
          message: "Salary assigned successfully (demo mode)",
        });
      }
      console.error("Error in createAssignment:", dbErr);
      res.status(500).json({ success: false, error: "Failed to assign salary structure" });
    } finally {
      if (client) client.release();
    }
  }

  async updateEmployeeStatutoryBanking(req, res) {
    try {
      const { employeeId } = req.params;
      const {
        pan_number,
        bank_name,
        bank_account_no,
        ifsc_code,
        uan_number,
        pf_number,
        esi_number,
        tax_regime,
        payment_mode,
      } = req.body;

      try {
        const result = await pool.query(
          `UPDATE employees SET
             pan_number = COALESCE($1, pan_number),
             bank_name = COALESCE($2, bank_name),
             bank_account_no = COALESCE($3, bank_account_no),
             ifsc_code = COALESCE($4, ifsc_code),
             uan_number = COALESCE($5, uan_number),
             pf_number = COALESCE($6, pf_number),
             esi_number = COALESCE($7, esi_number),
             tax_regime = COALESCE($8, tax_regime),
             payment_mode = COALESCE($9, payment_mode)
           WHERE employee_id = $10
           RETURNING employee_id, employee_code, first_name, last_name, pan_number, bank_name, bank_account_no, ifsc_code, uan_number, pf_number, esi_number, tax_regime`,
          [pan_number, bank_name, bank_account_no, ifsc_code, uan_number, pf_number, esi_number, tax_regime, payment_mode, employeeId]
        );

        if (result.rows.length > 0) {
          return res.json({ success: true, data: result.rows[0], message: "Employee banking and statutory details updated" });
        }
        if (!isDemoMode()) {
          return res.status(404).json({ success: false, error: "Employee not found" });
        }
      } catch (dbErr) {
        if (!isDemoMode()) {
          throw dbErr;
        }
        console.warn("[PayrollController] updateEmployeeStatutoryBanking demo fallback:", dbErr.message);
      }

      if (!isDemoMode()) {
        return res.status(404).json({ success: false, error: "Employee not found" });
      }

      // Update in mock assignments (demo mode only)
      const empIdx = MOCK_PAYROLL.assignments.findIndex(a => a.employee_id === employeeId);
      if (empIdx !== -1) {
        if (pan_number) MOCK_PAYROLL.assignments[empIdx].pan_number = pan_number;
        if (bank_name) MOCK_PAYROLL.assignments[empIdx].bank_name = bank_name;
        if (bank_account_no) MOCK_PAYROLL.assignments[empIdx].bank_account_no = bank_account_no;
        if (ifsc_code) MOCK_PAYROLL.assignments[empIdx].ifsc_code = ifsc_code;
        if (uan_number) MOCK_PAYROLL.assignments[empIdx].uan_number = uan_number;
        if (pf_number) MOCK_PAYROLL.assignments[empIdx].pf_number = pf_number;
        if (esi_number) MOCK_PAYROLL.assignments[empIdx].esi_number = esi_number;
        if (tax_regime) MOCK_PAYROLL.assignments[empIdx].tax_regime = tax_regime;
        if (payment_mode) MOCK_PAYROLL.assignments[empIdx].payment_mode = payment_mode;
      }

      res.json({
        success: true,
        data: { employee_id: employeeId, pan_number, bank_name, bank_account_no, ifsc_code, uan_number, pf_number, esi_number, tax_regime },
        message: "Employee banking and statutory details updated",
      });
    } catch (err) {
      console.error("Error in updateEmployeeStatutoryBanking:", err);
      res.status(500).json({ success: false, error: "Failed to update employee details" });
    }
  }

  // ==============================================================
  // 3. MONTHLY PAYROLL PROCESSING & LIFECYCLE
  // ==============================================================

  async checkReadiness(req, res) {
    try {
      const month = Number(req.query.month) || new Date().getMonth() + 1;
      const year = Number(req.query.year) || new Date().getFullYear();

      const inputPacket = await inputCollector.collectInputs(month, year);
      const readiness = await validationService.validateReadiness(inputPacket.employees, month, year);

      res.json({
        success: true,
        data: {
          month,
          year,
          startDate: inputPacket.startDate,
          endDate: inputPacket.endDate,
          totalCalendarDays: inputPacket.totalCalendarDays,
          employeeCount: inputPacket.employeeCount,
          readiness,
        },
      });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] checkReadiness demo fallback:", err.message);
        const month = Number(req.query.month) || new Date().getMonth() + 1;
        const year = Number(req.query.year) || new Date().getFullYear();
        return res.json({
          success: true,
          data: {
            month,
            year,
            startDate: `${year}-${String(month).padStart(2, "0")}-01`,
            endDate: `${year}-${String(month).padStart(2, "0")}-30`,
            totalCalendarDays: 30,
            employeeCount: MOCK_PAYROLL.assignments.length,
            readiness: {
              isValid: true,
              totalEmployees: MOCK_PAYROLL.assignments.length,
              readyEmployees: MOCK_PAYROLL.assignments.length,
              blockingCount: 0,
              warningCount: 0,
              blockingErrors: [],
              warnings: [],
            },
          },
        });
      }
      console.error("Error in checkReadiness:", err);
      res.status(500).json({ success: false, error: "Failed to run payroll readiness checks" });
    }
  }

  async calculateDraftRun(req, res) {
    const month = Number(req.body?.month) || new Date().getMonth() + 1;
    const year = Number(req.body?.year) || new Date().getFullYear();
    if (month < 1 || month > 12 || year < 2000 || year > 2100) {
      return res.status(400).json({ success: false, error: "Invalid month or year" });
    }

    let client = null;
    try {
      client = await pool.connect();
      await client.query("BEGIN");

      // Collect inputs
      const inputPacket = await inputCollector.collectInputs(month, year);

      // Validate readiness
      const readiness = await validationService.validateReadiness(inputPacket.employees, month, year);
      if (!readiness.isValid) {
        await client.query("ROLLBACK");
        return res.status(400).json({
          success: false,
          error: "Payroll calculation is blocked by validation errors.",
          details: readiness.blockingErrors,
        });
      }

      // Check if existing draft run exists for this month/year, if so overwrite/refresh
      const existingRunRes = await client.query(
        `SELECT * FROM payroll_runs WHERE month = $1 AND year = $2 FOR UPDATE`,
        [month, year]
      );

      let runId;
      const runCode = `PR-${year}-${String(month).padStart(2, "0")}`;

      if (existingRunRes.rows.length > 0) {
        const existingRun = existingRunRes.rows[0];
        if (existingRun.is_locked || existingRun.status === "FINALIZED" || existingRun.status === "PAID") {
          await client.query("ROLLBACK");
          return res.status(400).json({
            success: false,
            error: `Payroll run ${existingRun.run_code} is finalized/locked and cannot be recalculated.`,
          });
        }
        runId = existingRun.id;
        // Release any claims previously marked Processing for a non-finalized recalculation? Only keep finalized paid ones locked
        await client.query(`DELETE FROM salary_slips WHERE payroll_run_id = $1`, [runId]);
      } else {
        const newRunRes = await client.query(
          `INSERT INTO payroll_runs (
             run_code, month, year, start_date, end_date, status, total_working_days, created_by
           ) VALUES ($1, $2, $3, $4, $5, 'DRAFT', $6, $7) RETURNING id`,
          [runCode, month, year, inputPacket.startDate, inputPacket.endDate, inputPacket.totalCalendarDays, req.user.id]
        );
        runId = newRunRes.rows[0].id;
      }

      // Calculate each employee salary slip in memory (deterministic O(N))
      const calculatedSlips = [];
      let totalGross = 0;
      let totalDeductions = 0;
      let totalEmployerContributions = 0;
      let totalNet = 0;

      const slipCols = {
        slip_number: [],
        employee_id: [],
        structure_id: [],
        total_working_days: [],
        payment_days: [],
        lwp_days: [],
        timesheet_hours: [],
        gross_pay: [],
        total_deductions: [],
        employer_contributions: [],
        net_pay: [],
        rounded_net_pay: [],
        net_pay_in_words: [],
        bank_name: [],
        bank_account_no: [],
        ifsc_code: [],
        pan_number: [],
        uan_number: [],
        tax_regime: [],
        calculation_snapshot: [],
        policy_snapshot_json: [],
        compliance_advisories_json: [],
        statutory_breakdown_json: [],
        reconciliation_variance: [],
      };
      const settledClaimIds = [];

      for (const packet of inputPacket.employees) {
        const slipCalc = payrollEngine.calculateSalarySlip({
          employee: packet.employee,
          assignment: packet.assignment,
          structureItems: packet.structureItems,
          locationPolicy: packet.locationPolicy,
          totalWorkingDays: packet.attendance.totalWorkingDays,
          prorationBasis: packet.attendance.workingDaysMode,
          scheduledWorkingDays: packet.attendance.scheduledWorkingDays,
          holidaySet: packet.attendance.holidaySet,
          lwpDays: packet.attendance.lwpDays,
          timesheetHours: packet.attendance.timesheetHours,
          timesheetDays: packet.attendance.timesheetDays,
          reimbursements: packet.reimbursements,
          taxableReimbursements: packet.taxableReimbursements,
          month,
          year,
        });

        calculatedSlips.push({ packet, slipCalc });
        if (Array.isArray(packet.claimIds) && packet.claimIds.length > 0) {
          settledClaimIds.push(...packet.claimIds);
        }

        totalGross += slipCalc.grossPay;
        totalDeductions += slipCalc.totalDeductions;
        totalEmployerContributions += slipCalc.employerContributions;
        totalNet += slipCalc.roundedNetPay;

        const slipNumber = `SLIP/${year}/${String(month).padStart(2, "0")}/${packet.employee.employee_code}`;
        const snapshotPayload = { ...slipCalc, settledClaimIds: packet.claimIds || [] };

        slipCols.slip_number.push(slipNumber);
        slipCols.employee_id.push(packet.employee.employee_id);
        slipCols.structure_id.push(packet.assignment.structureId || null);
        slipCols.total_working_days.push(slipCalc.totalWorkingDays);
        slipCols.payment_days.push(slipCalc.paymentDays);
        slipCols.lwp_days.push(slipCalc.lwpDays);
        slipCols.timesheet_hours.push(packet.attendance.timesheetHours || 0);
        slipCols.gross_pay.push(slipCalc.grossPay);
        slipCols.total_deductions.push(slipCalc.totalDeductions);
        slipCols.employer_contributions.push(slipCalc.employerContributions);
        slipCols.net_pay.push(slipCalc.netPay);
        slipCols.rounded_net_pay.push(slipCalc.roundedNetPay);
        slipCols.net_pay_in_words.push(slipCalc.netPayInWords);
        slipCols.bank_name.push(packet.employee.bank_name || null);
        slipCols.bank_account_no.push(packet.employee.bank_account_no || null);
        slipCols.ifsc_code.push(packet.employee.ifsc_code || null);
        slipCols.pan_number.push(packet.employee.pan_number || null);
        slipCols.uan_number.push(packet.employee.uan_number || null);
        slipCols.tax_regime.push(packet.employee.tax_regime || "New");
        slipCols.calculation_snapshot.push(JSON.stringify(snapshotPayload));
        slipCols.policy_snapshot_json.push(slipCalc.policySnapshot ? JSON.stringify(slipCalc.policySnapshot) : null);
        slipCols.compliance_advisories_json.push(JSON.stringify(slipCalc.complianceAdvisories || []));
        slipCols.statutory_breakdown_json.push(JSON.stringify(slipCalc.statutoryDetails || {}));
        slipCols.reconciliation_variance.push(slipCalc.reconciliationVariance || 0);
      }

      if (calculatedSlips.length > 0) {
        // Batch INSERT all salary slips in a single UNNEST query
        const insertedSlipsRes = await client.query(
          `INSERT INTO salary_slips (
             slip_number, payroll_run_id, employee_id, structure_id, month, year, start_date, end_date,
             total_working_days, payment_days, lwp_days, timesheet_hours, gross_pay, total_deductions,
             employer_contributions, net_pay, rounded_net_pay, net_pay_in_words, status,
             bank_name, bank_account_no, ifsc_code, pan_number, uan_number, tax_regime, calculation_snapshot,
             policy_snapshot_json, compliance_advisories_json, statutory_breakdown_json, reconciliation_variance
           )
           SELECT
             u.slip_number, $1::uuid, u.employee_id, u.structure_id, $2::int, $3::int, $4::date, $5::date,
             u.total_working_days, u.payment_days, u.lwp_days, u.timesheet_hours, u.gross_pay, u.total_deductions,
             u.employer_contributions, u.net_pay, u.rounded_net_pay, u.net_pay_in_words, 'DRAFT',
             u.bank_name, u.bank_account_no, u.ifsc_code, u.pan_number, u.uan_number, u.tax_regime, u.calculation_snapshot,
             u.policy_snapshot_json, u.compliance_advisories_json, u.statutory_breakdown_json, u.reconciliation_variance
           FROM UNNEST(
             $6::varchar[],  $7::uuid[],     $8::int[],      $9::numeric[],  $10::numeric[], $11::numeric[],
             $12::numeric[], $13::numeric[], $14::numeric[], $15::numeric[], $16::numeric[], $17::numeric[],
             $18::text[],    $19::varchar[], $20::varchar[], $21::varchar[], $22::varchar[], $23::varchar[],
             $24::varchar[], $25::jsonb[],   $26::jsonb[],   $27::jsonb[],   $28::jsonb[],   $29::numeric[]
           ) AS u(
             slip_number, employee_id, structure_id, total_working_days, payment_days, lwp_days,
             timesheet_hours, gross_pay, total_deductions, employer_contributions, net_pay, rounded_net_pay,
             net_pay_in_words, bank_name, bank_account_no, ifsc_code, pan_number, uan_number,
             tax_regime, calculation_snapshot, policy_snapshot_json, compliance_advisories_json,
             statutory_breakdown_json, reconciliation_variance
           )
           RETURNING id, employee_id`,
          [
            runId,
            month,
            year,
            inputPacket.startDate,
            inputPacket.endDate,
            slipCols.slip_number,
            slipCols.employee_id,
            slipCols.structure_id,
            slipCols.total_working_days,
            slipCols.payment_days,
            slipCols.lwp_days,
            slipCols.timesheet_hours,
            slipCols.gross_pay,
            slipCols.total_deductions,
            slipCols.employer_contributions,
            slipCols.net_pay,
            slipCols.rounded_net_pay,
            slipCols.net_pay_in_words,
            slipCols.bank_name,
            slipCols.bank_account_no,
            slipCols.ifsc_code,
            slipCols.pan_number,
            slipCols.uan_number,
            slipCols.tax_regime,
            slipCols.calculation_snapshot,
            slipCols.policy_snapshot_json,
            slipCols.compliance_advisories_json,
            slipCols.statutory_breakdown_json,
            slipCols.reconciliation_variance,
          ]
        );

        const slipIdByEmp = new Map(insertedSlipsRes.rows.map((r) => [r.employee_id, r.id]));
        const itemSlipIds = [];
        const itemCodes = [];
        const itemNames = [];
        const itemTypes = [];
        const itemAmounts = [];
        const itemStatutory = [];
        const itemDescriptions = [];
        const itemOrders = [];

        for (const { slipCalc } of calculatedSlips) {
          const slipId = slipIdByEmp.get(slipCalc.employeeId);
          if (!slipId) continue;
          const allLineItems = [
            ...(slipCalc.earnings || []),
            ...(slipCalc.deductions || []),
            ...(slipCalc.employerBreakdown || []),
          ];
          allLineItems.forEach((item, idx) => {
            itemSlipIds.push(slipId);
            itemCodes.push(item.componentCode);
            itemNames.push(item.componentName);
            itemTypes.push(item.type);
            itemAmounts.push(Number(item.amount) || 0);
            itemStatutory.push(Boolean(item.isStatutory));
            itemDescriptions.push(item.notes || "");
            itemOrders.push(idx + 1);
          });
        }

        if (itemSlipIds.length > 0) {
          await client.query(
            `INSERT INTO salary_slip_items (
               salary_slip_id, component_code, component_name, type, amount, is_statutory, description, display_order
             )
             SELECT * FROM UNNEST(
               $1::uuid[], $2::varchar[], $3::varchar[], $4::varchar[],
               $5::numeric[], $6::boolean[], $7::text[], $8::int[]
             )`,
            [itemSlipIds, itemCodes, itemNames, itemTypes, itemAmounts, itemStatutory, itemDescriptions, itemOrders]
          );
        }

        if (settledClaimIds.length > 0) {
          await client.query(
            `UPDATE expense_claims SET reimbursement_status = 'Processing'
             WHERE id = ANY($1::uuid[]) AND status = 'Approved' AND reimbursement_status = 'Unpaid'`,
            [settledClaimIds]
          );
        }
      }

      // Reset workflow approval/rejection metadata and update run aggregates
      await client.query(
        `UPDATE payroll_runs SET
           total_employees = $1,
           total_gross_pay = $2,
           total_deductions = $3,
           total_employer_contributions = $4,
           total_net_pay = $5,
           status = 'DRAFT',
           submitted_by = NULL,
           submitted_at = NULL,
           approved_by = NULL,
           approved_at = NULL,
           approval_notes = NULL,
           rejection_reason = NULL,
           updated_at = CURRENT_TIMESTAMP
         WHERE id = $6`,
        [calculatedSlips.length, totalGross, totalDeductions, totalEmployerContributions, totalNet, runId]
      );

      // Audit Log
      await client.query(
        `INSERT INTO payroll_audit_logs (actor_id, actor_name, action, entity_type, entity_id, changes)
         VALUES ($1, $2, 'CALCULATE_DRAFT', 'PAYROLL_RUN', $3, $4)`,
        [req.user.id, req.user.email, runId, JSON.stringify({ month, year, employees: calculatedSlips.length, totalNet })]
      );

      await client.query("COMMIT");

      res.status(200).json({
        success: true,
        data: {
          runId,
          runCode,
          month,
          year,
          employeeCount: calculatedSlips.length,
          totalGrossPay: totalGross,
          totalDeductions,
          totalEmployerContributions,
          totalNetPay: totalNet,
        },
        message: `Draft payroll for ${month}/${year} calculated successfully for ${calculatedSlips.length} employees.`,
      });
    } catch (err) {
      if (client) await client.query("ROLLBACK").catch(() => {});
      if (isDemoMode()) {
        console.warn("[PayrollController] calculateDraftRun demo fallback:", err.message);
        const runId = `pr-${year}-${String(month).padStart(2, "0")}`;
        const runCode = `PR-${year}-${String(month).padStart(2, "0")}`;
        return res.status(200).json({
          success: true,
          data: {
            runId,
            runCode,
            month,
            year,
            employeeCount: MOCK_PAYROLL.slips.length,
            totalGrossPay: 820000,
            totalDeductions: 131600,
            totalEmployerContributions: 44840,
            totalNetPay: 688400,
          },
          message: `Draft payroll for ${month}/${year} calculated successfully for ${MOCK_PAYROLL.slips.length} employees (demo mode).`,
        });
      }
      console.error("Error in calculateDraftRun:", err);
      res.status(500).json({ success: false, error: "Failed to calculate draft payroll run" });
    } finally {
      if (client) client.release();
    }
  }

  async getPayrollRuns(req, res) {
    try {
      const result = await pool.query(
        `SELECT pr.*, 
           sub.first_name AS submitted_by_name,
           appr.first_name AS approved_by_name,
           fin.first_name AS finalized_by_name
         FROM payroll_runs pr
         LEFT JOIN employees sub ON sub.employee_id = pr.submitted_by
         LEFT JOIN employees appr ON appr.employee_id = pr.approved_by
         LEFT JOIN employees fin ON fin.employee_id = pr.finalized_by
         ORDER BY pr.year DESC, pr.month DESC`
      );
      if (result.rows.length === 0) {
        return res.json({ success: true, data: isDemoMode() ? MOCK_PAYROLL.runs : [] });
      }
      res.json({ success: true, data: result.rows });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] getPayrollRuns demo fallback:", err.message);
        return res.json({ success: true, data: MOCK_PAYROLL.runs });
      }
      console.error("Error in getPayrollRuns:", err);
      res.status(500).json({ success: false, error: "Failed to load payroll runs" });
    }
  }

  async getPayrollRunById(req, res) {
    try {
      const { id } = req.params;
      const runRes = await pool.query(
        `SELECT pr.*, 
           sub.first_name || ' ' || sub.last_name AS submitted_by_name,
           appr.first_name || ' ' || appr.last_name AS approved_by_name,
           fin.first_name || ' ' || fin.last_name AS finalized_by_name
         FROM payroll_runs pr
         LEFT JOIN employees sub ON sub.employee_id = pr.submitted_by
         LEFT JOIN employees appr ON appr.employee_id = pr.approved_by
         LEFT JOIN employees fin ON fin.employee_id = pr.finalized_by
         WHERE pr.id = $1`,
        [id]
      );

      if (runRes.rows.length === 0) {
        if (isDemoMode()) {
          const fallbackRun = MOCK_PAYROLL.runs.find(r => r.id === id) || MOCK_PAYROLL.runs[0];
          return res.json({
            success: true,
            data: {
              run: fallbackRun,
              slips: MOCK_PAYROLL.slips,
              departmentBreakdown: MOCK_PAYROLL.deptBreakdown,
            },
          });
        }
        return res.status(404).json({ success: false, error: "Payroll run not found" });
      }

      const run = runRes.rows[0];

      // Get slips
      const slipsRes = await pool.query(
        `SELECT ss.*, e.employee_code, e.first_name, e.last_name, e.email, e.designation, d.name AS department_name
         FROM salary_slips ss
         JOIN employees e ON e.employee_id = ss.employee_id
         LEFT JOIN departments d ON d.id = e.department
         WHERE ss.payroll_run_id = $1
         ORDER BY e.employee_code ASC`,
        [id]
      );

      // Department cost breakdown
      const deptBreakdown = {};
      for (const slip of slipsRes.rows) {
        const dept = slip.department_name || "Unassigned";
        if (!deptBreakdown[dept]) {
          deptBreakdown[dept] = { count: 0, gross: 0, net: 0, employerCost: 0 };
        }
        deptBreakdown[dept].count++;
        deptBreakdown[dept].gross += Number(slip.gross_pay);
        deptBreakdown[dept].net += Number(slip.rounded_net_pay);
        deptBreakdown[dept].employerCost += Number(slip.employer_contributions);
      }

      res.json({
        success: true,
        data: {
          run,
          slips: slipsRes.rows,
          departmentBreakdown: deptBreakdown,
        },
      });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] getPayrollRunById demo fallback:", err.message);
        const fallbackRun = MOCK_PAYROLL.runs.find(r => r.id === req.params.id) || MOCK_PAYROLL.runs[0];
        return res.json({
          success: true,
          data: {
            run: fallbackRun,
            slips: MOCK_PAYROLL.slips,
            departmentBreakdown: MOCK_PAYROLL.deptBreakdown,
          },
        });
      }
      console.error("Error in getPayrollRunById:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Failed to load payroll run details" });
    }
  }

  async submitPayrollRun(req, res) {
    let client = null;
    try {
      const { id } = req.params;
      client = await pool.connect();
      await client.query("BEGIN");

      const runRes = await client.query(`SELECT * FROM payroll_runs WHERE id = $1 FOR UPDATE`, [id]);
      if (runRes.rows.length === 0) {
        await client.query("ROLLBACK");
        return res.status(404).json({ success: false, error: "Payroll run not found" });
      }

      const run = runRes.rows[0];
      if (run.status !== "DRAFT" && run.status !== "REJECTED") {
        await client.query("ROLLBACK");
        return res.status(400).json({ success: false, error: `Run cannot be submitted in status ${run.status}` });
      }

      await client.query(
        `UPDATE payroll_runs SET
           status = 'SUBMITTED',
           submitted_by = $1,
           submitted_at = CURRENT_TIMESTAMP,
           updated_at = CURRENT_TIMESTAMP
         WHERE id = $2`,
        [req.user.id, id]
      );

      await client.query(
        `UPDATE salary_slips SET status = 'SUBMITTED' WHERE payroll_run_id = $1`,
        [id]
      );

      await client.query(
        `INSERT INTO payroll_audit_logs (actor_id, actor_name, action, entity_type, entity_id, changes)
         VALUES ($1, $2, 'SUBMIT_FOR_APPROVAL', 'PAYROLL_RUN', $3, $4)`,
        [req.user.id, req.user.email, id, JSON.stringify({ previousStatus: run.status, newStatus: "SUBMITTED" })]
      );

      await client.query("COMMIT");
      res.json({ success: true, message: "Payroll run submitted for approval" });
    } catch (err) {
      if (client) await client.query("ROLLBACK").catch(() => {});
      if (isDemoMode()) {
        console.warn("[PayrollController] submitPayrollRun demo fallback:", err.message);
        const run = MOCK_PAYROLL.runs.find(r => r.id === req.params.id) || MOCK_PAYROLL.runs[0];
        if (run) {
          run.status = "SUBMITTED";
          run.submitted_by = req.user?.id || null;
        }
        return res.json({ success: true, message: "Payroll run submitted for approval (demo mode)" });
      }
      console.error("Error in submitPayrollRun:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Failed to submit payroll run" });
    } finally {
      if (client) client.release();
    }
  }

  // ================================================================
  // REJECT PAYROLL RUN (Checker → back to Maker for correction)
  // POST /api/payroll/runs/:id/reject
  // Strict 2-person Maker-Checker: checker must differ from submitter (all roles)
  // ================================================================
  async rejectPayrollRun(req, res) {
    const { id } = req.params;
    const { rejectionReason } = req.body || {};

    if (!rejectionReason || !String(rejectionReason).trim()) {
      return res.status(400).json({ success: false, error: "Rejection reason is required" });
    }

    let client = null;
    try {
      client = await pool.connect();
      await client.query("BEGIN");

      const runRes = await client.query(`SELECT * FROM payroll_runs WHERE id = $1 FOR UPDATE`, [id]);
      if (runRes.rows.length === 0) {
        await client.query("ROLLBACK");
        return res.status(404).json({ success: false, error: "Payroll run not found" });
      }

      const run = runRes.rows[0];
      if (run.status !== "SUBMITTED") {
        await client.query("ROLLBACK");
        return res.status(400).json({ success: false, error: `Only SUBMITTED runs can be rejected. Current: ${run.status}` });
      }

      const submittedById = (run.submitted_by || "").toString().toLowerCase().trim();
      const currentUserId = (req.user?.id || req.user?.employee_id || "").toString().toLowerCase().trim();
      if (submittedById && currentUserId && submittedById === currentUserId) {
        await client.query("ROLLBACK");
        return res.status(403).json({
          success: false,
          error: "Maker-Checker Separation Violation: Submitter cannot reject their own payroll run.",
        });
      }

      const cleanReason = String(rejectionReason).trim();
      await client.query(
        `UPDATE payroll_runs SET
           status = 'REJECTED',
           rejection_reason = $1,
           approval_notes = $1,
           updated_at = CURRENT_TIMESTAMP
         WHERE id = $2`,
        [cleanReason, id]
      );

      await client.query(
        `UPDATE salary_slips SET status = 'DRAFT' WHERE payroll_run_id = $1`,
        [id]
      );

      await client.query(
        `INSERT INTO payroll_audit_logs (actor_id, actor_name, action, entity_type, entity_id, changes)
         VALUES ($1, $2, 'REJECT_RUN', 'PAYROLL_RUN', $3, $4)`,
        [req.user?.id, req.user?.email, id, JSON.stringify({ rejectedBy: req.user?.id, reason: cleanReason })]
      );

      await client.query("COMMIT");
      res.json({ success: true, message: "Payroll run rejected. The submitter can correct and re-submit." });
    } catch (err) {
      if (client) await client.query("ROLLBACK").catch(() => {});
      if (isDemoMode()) {
        console.warn("[PayrollController] rejectPayrollRun demo fallback:", err.message);
        const run = MOCK_PAYROLL.runs.find(r => r.id === req.params.id) || MOCK_PAYROLL.runs[0];
        if (run) {
          run.status = "REJECTED";
          run.rejection_reason = String(rejectionReason).trim();
        }
        return res.json({ success: true, message: "Payroll run rejected (demo mode)" });
      }
      console.error("Error in rejectPayrollRun:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Failed to reject payroll run" });
    } finally {
      if (client) client.release();
    }
  }

  async approvePayrollRun(req, res) {
    let client = null;
    try {
      const { id } = req.params;
      const { approvalNotes } = req.body || {};

      client = await pool.connect();
      await client.query("BEGIN");

      const runRes = await client.query(`SELECT * FROM payroll_runs WHERE id = $1 FOR UPDATE`, [id]);
      if (runRes.rows.length === 0) {
        await client.query("ROLLBACK");
        return res.status(404).json({ success: false, error: "Payroll run not found" });
      }

      const run = runRes.rows[0];
      if (run.status !== "SUBMITTED") {
        await client.query("ROLLBACK");
        return res.status(400).json({ success: false, error: `Run must be in SUBMITTED status to approve. Current: ${run.status}` });
      }

      // Strict 2-person Maker-Checker enforcement (matches DB chk_maker_checker_distinct across all roles)
      const submittedById = (run.submitted_by || "").toString().toLowerCase().trim();
      const currentUserId = (req.user?.id || req.user?.employee_id || "").toString().toLowerCase().trim();
      if (submittedById && currentUserId && submittedById === currentUserId) {
        await client.query("ROLLBACK");
        return res.status(403).json({
          success: false,
          error: "Maker-Checker Separation Violation: Submitter cannot approve their own payroll run.",
        });
      }

      await client.query(
        `UPDATE payroll_runs SET
           status = 'APPROVED',
           approved_by = $1,
           approved_at = CURRENT_TIMESTAMP,
           approval_notes = $2,
           updated_at = CURRENT_TIMESTAMP
         WHERE id = $3`,
        [req.user?.id, approvalNotes || "Approved", id]
      );

      await client.query(
        `UPDATE salary_slips SET status = 'APPROVED' WHERE payroll_run_id = $1`,
        [id]
      );

      await client.query(
        `INSERT INTO payroll_audit_logs (actor_id, actor_name, action, entity_type, entity_id, changes)
         VALUES ($1, $2, 'APPROVE_RUN', 'PAYROLL_RUN', $3, $4)`,
        [req.user?.id, req.user?.email, id, JSON.stringify({ approvedBy: req.user?.id, notes: approvalNotes })]
      );

      await client.query("COMMIT");
      res.json({ success: true, message: "Payroll run approved successfully" });
    } catch (err) {
      if (client) await client.query("ROLLBACK").catch(() => {});
      if (isDemoMode()) {
        console.warn("[PayrollController] approvePayrollRun demo fallback:", err.message);
        const run = MOCK_PAYROLL.runs.find(r => r.id === req.params.id) || MOCK_PAYROLL.runs[0];
        if (run) {
          const submittedById = (run.submitted_by || "").toString().toLowerCase().trim();
          const currentUserId = (req.user?.id || "").toString().toLowerCase().trim();
          if (submittedById && currentUserId && submittedById === currentUserId) {
            return res.status(403).json({
              success: false,
              error: "Maker-Checker Separation Violation: Submitter cannot approve their own payroll run.",
            });
          }
          run.status = "APPROVED";
        }
        return res.json({ success: true, message: "Payroll run approved successfully (demo mode)" });
      }
      if (err.code === "23514") {
        return res.status(403).json({
          success: false,
          error: "Maker-Checker Separation Violation: Approver must be distinct from submitter.",
        });
      }
      console.error("Error in approvePayrollRun:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Failed to approve payroll run" });
    } finally {
      if (client) client.release();
    }
  }

  async finalizePayrollRun(req, res) {
    let client = null;
    try {
      const { id } = req.params;
      client = await pool.connect();
      await client.query("BEGIN");

      const runRes = await client.query(`SELECT * FROM payroll_runs WHERE id = $1 FOR UPDATE`, [id]);
      if (runRes.rows.length === 0) {
        await client.query("ROLLBACK");
        return res.status(404).json({ success: false, error: "Payroll run not found" });
      }

      const run = runRes.rows[0];
      if (run.status !== "APPROVED") {
        await client.query("ROLLBACK");
        return res.status(400).json({ success: false, error: `Run must be in APPROVED status to finalize. Current: ${run.status}` });
      }

      await client.query(
        `UPDATE payroll_runs SET
           status = 'FINALIZED',
           is_locked = TRUE,
           finalized_by = $1,
           finalized_at = CURRENT_TIMESTAMP,
           updated_at = CURRENT_TIMESTAMP
         WHERE id = $2`,
        [req.user?.id, id]
      );

      await client.query(
        `UPDATE salary_slips SET status = 'FINALIZED' WHERE payroll_run_id = $1`,
        [id]
      );

      // Mark only expense claims included in this specific run's salary_slips as Paid
      const slipSnapsRes = await client.query(
        `SELECT calculation_snapshot FROM salary_slips WHERE payroll_run_id = $1`,
        [id]
      );
      const claimIds = [];
      for (const row of slipSnapsRes.rows) {
        const snap = this._parseJsonSafe(row.calculation_snapshot);
        if (Array.isArray(snap?.settledClaimIds)) {
          claimIds.push(...snap.settledClaimIds);
        }
      }
      const uniqueClaimIds = [...new Set(claimIds.filter(Boolean))];
      if (uniqueClaimIds.length > 0) {
        await client.query(
          `UPDATE expense_claims
           SET reimbursement_status = 'Paid', paid_in_payroll_run_id = $1
           WHERE id = ANY($2::uuid[]) AND status = 'Approved'`,
          [id, uniqueClaimIds]
        );
      }

      await client.query(
        `INSERT INTO payroll_audit_logs (actor_id, actor_name, action, entity_type, entity_id, changes)
         VALUES ($1, $2, 'FINALIZE_RUN', 'PAYROLL_RUN', $3, $4)`,
        [req.user?.id, req.user?.email, id, JSON.stringify({ locked: true, finalizedBy: req.user?.id, settledClaims: uniqueClaimIds.length })]
      );

      await client.query("COMMIT");
      res.json({ success: true, message: "Payroll run finalized and locked successfully. Payslips published to employee portal." });
    } catch (err) {
      if (client) await client.query("ROLLBACK").catch(() => {});
      if (isDemoMode()) {
        console.warn("[PayrollController] finalizePayrollRun demo fallback:", err.message);
        const run = MOCK_PAYROLL.runs.find(r => r.id === req.params.id) || MOCK_PAYROLL.runs[0];
        if (run) run.status = "FINALIZED";
        return res.json({ success: true, message: "Payroll run finalized and locked successfully (demo mode)." });
      }
      console.error("Error in finalizePayrollRun:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Failed to finalize payroll run" });
    } finally {
      if (client) client.release();
    }
  }

  async recordPayment(req, res) {
    let client = null;
    try {
      const { id } = req.params;
      const { payment_date, payment_reference, payment_notes } = req.body || {};

      client = await pool.connect();
      await client.query("BEGIN");

      const runRes = await client.query(`SELECT * FROM payroll_runs WHERE id = $1 FOR UPDATE`, [id]);
      if (runRes.rows.length === 0) {
        await client.query("ROLLBACK");
        return res.status(404).json({ success: false, error: "Payroll run not found" });
      }

      const run = runRes.rows[0];
      if (run.status !== "FINALIZED") {
        await client.query("ROLLBACK");
        return res.status(400).json({
          success: false,
          error: `Run must be FINALIZED before recording payment. Current: ${run.status}`,
        });
      }

      await client.query(
        `UPDATE payroll_runs SET
           status = 'PAID',
           payment_date = $1,
           payment_reference = $2,
           payment_notes = $3,
           updated_at = CURRENT_TIMESTAMP
         WHERE id = $4`,
        [payment_date || new Date().toISOString().split("T")[0], payment_reference || null, payment_notes || null, id]
      );

      await client.query(
        `UPDATE salary_slips SET status = 'PAID' WHERE payroll_run_id = $1`,
        [id]
      );

      await client.query(
        `INSERT INTO payroll_audit_logs (actor_id, actor_name, action, entity_type, entity_id, changes)
         VALUES ($1, $2, 'RECORD_PAYMENT', 'PAYROLL_RUN', $3, $4)`,
        [req.user?.id, req.user?.email, id, JSON.stringify({ payment_date, payment_reference })]
      );

      await client.query("COMMIT");
      res.json({ success: true, message: "Bank salary payment confirmed and recorded successfully." });
    } catch (err) {
      if (client) await client.query("ROLLBACK").catch(() => {});
      if (isDemoMode()) {
        console.warn("[PayrollController] recordPayment demo fallback:", err.message);
        const run = MOCK_PAYROLL.runs.find(r => r.id === req.params.id) || MOCK_PAYROLL.runs[0];
        if (run) run.status = "PAID";
        return res.json({ success: true, message: "Bank salary payment confirmed and recorded successfully (demo mode)." });
      }
      console.error("Error in recordPayment:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Failed to record payroll payment" });
    } finally {
      if (client) client.release();
    }
  }

  // ==============================================================
  // 4. PAYSLIP DETAIL & BANK PAYMENT FILE EXPORT
  // ==============================================================

  _parseJsonSafe(raw) {
    if (!raw) return {};
    if (typeof raw !== "string") return raw;
    try {
      return JSON.parse(raw);
    } catch {
      return {};
    }
  }

  _resolveMockSlipPayload(id, reqUser) {
    const isRunFallbackId = typeof id === "string" && id.startsWith("slip-PR-");
    const isEmployee = reqUser?.role === "EMPLOYEE";

    const fallbackMatch = isRunFallbackId
      ? MOCK_PAYROLL.slips.find(
          (s) => s.employee_id === reqUser?.id || s.employee_code === reqUser?.employeeCode
        )
      : MOCK_PAYROLL.slips.find((s) => s.id === id || s.employee_code === id);

    // Enforce horizontal IDOR isolation even in demo/fallback mode
    if (fallbackMatch && isEmployee && fallbackMatch.employee_id !== reqUser?.id) {
      return { forbidden: true };
    }

    if (!fallbackMatch) {
      if (isEmployee && !isRunFallbackId) {
        return { forbidden: true };
      }
      const baseSample = MOCK_PAYROLL.sampleSlipData;
      if (isEmployee) {
        return {
          ...baseSample,
          slip: applyBankMasking(
            {
              ...baseSample.slip,
              id,
              employee_id: reqUser?.id,
              employee_code: reqUser?.employeeCode || "EMP",
              first_name: reqUser?.email?.split("@")[0] || "Employee",
              last_name: "",
            },
            reqUser
          ),
        };
      }
      return baseSample;
    }

    const snap = this._parseJsonSafe(fallbackMatch.calculation_snapshot);
    const runMatch = isRunFallbackId
      ? MOCK_PAYROLL.runs.find((r) => `slip-${r.run_code}` === id)
      : null;

    const slip = runMatch
      ? {
          ...fallbackMatch,
          id,
          month: runMatch.month,
          year: runMatch.year,
          slip_number: `SLIP/${runMatch.year}/${String(runMatch.month).padStart(2, "0")}/${fallbackMatch.employee_code}`,
          status: runMatch.status,
        }
      : fallbackMatch;

    return {
      slip: applyBankMasking(slip, reqUser),
      earnings: (snap.earnings || []).map((e) => ({ component_name: e.componentName || e.name, amount: e.amount, description: e.notes || e.description })),
      deductions: (snap.deductions || []).map((d) => ({ component_name: d.componentName || d.name, amount: d.amount, description: d.notes || d.description })),
      employerContributions: [
        { component_name: "Provident Fund (Employer)", amount: snap.statutoryDetails?.epf?.totalEmployerPf || 0 },
        { component_name: "Gratuity Provision", amount: Math.round(Number(fallbackMatch.gross_pay || 0) * 0.5 * 0.0481) },
      ],
    };
  }

  async getSalarySlip(req, res) {
    try {
      const { id } = req.params;
      const slipRes = await pool.query(
        `SELECT ss.*, pr.status AS run_status,
           e.employee_code, e.first_name, e.last_name, e.email, e.doj, e.designation,
           d.name AS department_name
         FROM salary_slips ss
         JOIN payroll_runs pr ON pr.id = ss.payroll_run_id
         JOIN employees e ON e.employee_id = ss.employee_id
         LEFT JOIN departments d ON d.id = e.department
         WHERE ss.id = $1`,
        [id]
      );

      if (slipRes.rows.length === 0) {
        const isMockSlipId = typeof id === "string" && (id.startsWith("slip-") || id.startsWith("SH-"));
        if (!isMockSlipId || !isDemoMode()) {
          return res.status(404).json({ success: false, error: "Salary slip not found" });
        }
        const payload = this._resolveMockSlipPayload(id, req.user);
        if (payload.forbidden) {
          return res.status(403).json({ success: false, error: "Access denied. You can only view your own salary slips." });
        }
        return res.json({ success: true, data: payload });
      }

      const slip = slipRes.rows[0];

      // Enforce data isolation & publish state: Employees can only view their own finalized/paid slips
      if (req.user?.role === "EMPLOYEE") {
        if (slip.employee_id !== req.user?.id) {
          return res.status(403).json({ success: false, error: "Access denied. You can only view your own salary slips." });
        }
        if (!["FINALIZED", "PAID"].includes(slip.run_status)) {
          return res.status(403).json({ success: false, error: "Salary slip has not been finalized/published yet." });
        }
      }

      const itemsRes = await pool.query(
        `SELECT * FROM salary_slip_items WHERE salary_slip_id = $1 ORDER BY display_order ASC, id ASC`,
        [id]
      );

      let earnings = itemsRes.rows.filter((i) => i.type === "EARNING");
      let deductions = itemsRes.rows.filter((i) => i.type === "DEDUCTION");
      let employer = itemsRes.rows.filter((i) => i.type === "EMPLOYER_CONTRIBUTION");

      // Fallback to calculation_snapshot if line-item rows were not persisted
      if (itemsRes.rows.length === 0 && slip.calculation_snapshot) {
        const snap = this._parseJsonSafe(slip.calculation_snapshot);
        earnings = (snap.earnings || []).map((e) => ({
          component_name: e.componentName || e.name,
          amount: e.amount,
          description: e.notes || e.description,
        }));
        deductions = (snap.deductions || []).map((d) => ({
          component_name: d.componentName || d.name,
          amount: d.amount,
          description: d.notes || d.description,
        }));
        employer = (snap.employerBreakdown || []).map((c) => ({
          component_name: c.componentName || c.name,
          amount: c.amount,
          description: c.notes || c.description,
        }));
      }

      // Apply bank account masking for non-admin/non-HR roles
      const maskedSlip = applyBankMasking(slip, req.user);

      res.json({
        success: true,
        data: {
          slip: maskedSlip,
          earnings,
          deductions,
          employerContributions: employer,
        },
      });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] getSalarySlip demo fallback:", err.message);
        const payload = this._resolveMockSlipPayload(req.params.id, req.user);
        if (payload.forbidden) {
          return res.status(403).json({ success: false, error: "Access denied. You can only view your own salary slips." });
        }
        return res.json({ success: true, data: payload });
      }
      console.error("Error in getSalarySlip:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Failed to load salary slip" });
    }
  }

  async exportBankPaymentFile(req, res) {
    try {
      const { id } = req.params;
      const runRes = await pool.query(`SELECT * FROM payroll_runs WHERE id = $1`, [id]);
      let run = runRes.rows[0];
      let slips = [];

      if (!run) {
        if (!isDemoMode()) {
          return res.status(404).json({ success: false, error: "Payroll run not found" });
        }
        run = MOCK_PAYROLL.runs.find(r => r.id === id) || MOCK_PAYROLL.runs[0];
        slips = MOCK_PAYROLL.slips;
      } else {
        if (!["FINALIZED", "PAID"].includes(run.status)) {
          return res.status(400).json({
            success: false,
            error: `Bank NEFT file can only be exported after payroll run is FINALIZED or PAID. Current: ${run.status}`,
          });
        }
        const slipsRes = await pool.query(
          `SELECT ss.*, e.employee_code, e.first_name, e.last_name, e.email
           FROM salary_slips ss
           JOIN employees e ON e.employee_id = ss.employee_id
           WHERE ss.payroll_run_id = $1 AND ss.rounded_net_pay > 0
           ORDER BY e.employee_code ASC`,
          [id]
        );
        slips = slipsRes.rows;
      }

      const exportResult = bankExportService.generateBankPaymentCSV(run, slips);

      res.setHeader("Content-Type", "text/csv");
      res.setHeader("Content-Disposition", `attachment; filename="${exportResult.filename}"`);
      return res.status(200).send(exportResult.content);
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] exportBankPaymentFile demo fallback:", err.message);
        const exportResult = bankExportService.generateBankPaymentCSV(MOCK_PAYROLL.runs[0], MOCK_PAYROLL.slips);
        res.setHeader("Content-Type", "text/csv");
        res.setHeader("Content-Disposition", `attachment; filename="${exportResult.filename}"`);
        return res.status(200).send(exportResult.content);
      }
      console.error("Error in exportBankPaymentFile:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Failed to export bank payment file" });
    }
  }

  // ==============================================================
  // 5. EMPLOYEE SELF-SERVICE PORTAL
  // ==============================================================

  async getMySalarySlips(req, res) {
    try {
      const employeeId = req.user?.id;
      const result = await pool.query(
        `SELECT ss.id, ss.slip_number, ss.month, ss.year, ss.start_date, ss.end_date,
                ss.payment_days, ss.gross_pay, ss.total_deductions, ss.rounded_net_pay, ss.status
         FROM salary_slips ss
         JOIN payroll_runs pr ON pr.id = ss.payroll_run_id
         WHERE ss.employee_id = $1 AND pr.status IN ('FINALIZED', 'PAID')
         ORDER BY ss.year DESC, ss.month DESC`,
        [employeeId]
      );

      if (result.rows.length === 0) {
        if (!isDemoMode()) {
          return res.json({ success: true, data: [] });
        }
        return res.json({
          success: true,
          data: MOCK_PAYROLL.runs.map(r => ({
            id: `slip-${r.run_code}`,
            slip_number: `SLIP/${r.year}/${String(r.month).padStart(2, "0")}/${req.user?.employee_code || "SH-001"}`,
            month: r.month,
            year: r.year,
            start_date: `${r.year}-${String(r.month).padStart(2, "0")}-01`,
            end_date: `${r.year}-${String(r.month).padStart(2, "0")}-30`,
            payment_days: 30,
            gross_pay: 100000,
            total_deductions: 8284,
            rounded_net_pay: 91716,
            status: r.status,
          })),
        });
      }

      res.json({ success: true, data: result.rows });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] getMySalarySlips demo fallback:", err.message);
        return res.json({
          success: true,
          data: MOCK_PAYROLL.runs.map(r => ({
            id: `slip-${r.run_code}`,
            slip_number: `SLIP/${r.year}/${String(r.month).padStart(2, "0")}/${req.user?.employee_code || "SH-001"}`,
            month: r.month,
            year: r.year,
            start_date: `${r.year}-${String(r.month).padStart(2, "0")}-01`,
            end_date: `${r.year}-${String(r.month).padStart(2, "0")}-30`,
            payment_days: 30,
            gross_pay: 100000,
            total_deductions: 8284,
            rounded_net_pay: 91716,
            status: r.status,
          })),
        });
      }
      console.error("Error in getMySalarySlips:", err);
      res.status(500).json({ success: false, error: "Failed to load salary slips" });
    }
  }

  async getStatutoryReports(req, res) {
    try {
      const month = Number(req.query.month) || new Date().getMonth() + 1;
      const year = Number(req.query.year) || new Date().getFullYear();

      // Aggregate all slips for month/year
      const slipsRes = await pool.query(
        `SELECT ss.*, e.employee_code, e.first_name, e.last_name, e.pan_number, e.uan_number, e.pf_number, e.esi_number, d.name AS department_name
         FROM salary_slips ss
         JOIN employees e ON e.employee_id = ss.employee_id
         LEFT JOIN departments d ON d.id = e.department
         WHERE ss.month = $1 AND ss.year = $2`,
        [month, year]
      );

      // Line items breakdown
      const itemsRes = await pool.query(
        `SELECT ssi.component_code, ssi.type, SUM(ssi.amount) AS total_amount, COUNT(ssi.id) AS count
         FROM salary_slip_items ssi
         JOIN salary_slips ss ON ss.id = ssi.salary_slip_id
         WHERE ss.month = $1 AND ss.year = $2
         GROUP BY ssi.component_code, ssi.type`,
        [month, year]
      );

      if (slipsRes.rows.length === 0) {
        if (!isDemoMode()) {
          return res.json({
            success: true,
            data: {
              month,
              year,
              employeeCount: 0,
              slips: [],
              componentBreakdown: [],
            },
          });
        }
        return res.json({
          success: true,
          data: {
            month,
            year,
            employeeCount: MOCK_PAYROLL.slips.length,
            slips: MOCK_PAYROLL.slips,
            componentBreakdown: [
              { component_code: "BASIC", type: "EARNING", total_amount: 410000, count: 8 },
              { component_code: "HRA", type: "EARNING", total_amount: 205000, count: 8 },
              { component_code: "SPECIAL_ALLOWANCE", type: "EARNING", total_amount: 205000, count: 8 },
              { component_code: "PF_EMPLOYEE", type: "DEDUCTION", total_amount: 24000, count: 8 },
              { component_code: "PF_EMPLOYER", type: "EMPLOYER_CONTRIBUTION", total_amount: 25600, count: 8 },
              { component_code: "PT_MAHARASHTRA", type: "DEDUCTION", total_amount: 1600, count: 8 },
              { component_code: "TDS", type: "DEDUCTION", total_amount: 48000, count: 8 },
            ],
          },
        });
      }

      res.json({
        success: true,
        data: {
          month,
          year,
          employeeCount: slipsRes.rows.length,
          slips: slipsRes.rows,
          componentBreakdown: itemsRes.rows,
        },
      });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] getStatutoryReports demo fallback:", err.message);
        const month = Number(req.query.month) || new Date().getMonth() + 1;
        const year = Number(req.query.year) || new Date().getFullYear();
        return res.json({
          success: true,
          data: {
            month,
            year,
            employeeCount: MOCK_PAYROLL.slips.length,
            slips: MOCK_PAYROLL.slips,
            componentBreakdown: [
              { component_code: "BASIC", type: "EARNING", total_amount: 410000, count: 8 },
              { component_code: "HRA", type: "EARNING", total_amount: 205000, count: 8 },
              { component_code: "SPECIAL_ALLOWANCE", type: "EARNING", total_amount: 205000, count: 8 },
              { component_code: "PF_EMPLOYEE", type: "DEDUCTION", total_amount: 24000, count: 8 },
              { component_code: "PF_EMPLOYER", type: "EMPLOYER_CONTRIBUTION", total_amount: 25600, count: 8 },
              { component_code: "PT_MAHARASHTRA", type: "DEDUCTION", total_amount: 1600, count: 8 },
              { component_code: "TDS", type: "DEDUCTION", total_amount: 48000, count: 8 },
            ],
          },
        });
      }
      console.error("Error in getStatutoryReports:", err);
      res.status(500).json({ success: false, error: "Failed to load statutory reports" });
    }
  }

  // ================================================================
  // CTC BREAKUP CALCULATOR — Zero-mismatch reverse CTC engine
  // POST /api/payroll/calculate-ctc-breakup
  //
  // Inputs:
  //   annualCtc       — Annual Cost to Company (₹)
  //   pfCeilingMode   — '15000' | '25000' | 'ACTUAL'
  //   hraType         — 'METRO' (50% of basic) | 'NON_METRO' (40% of basic)
  //   basicPercent    — % of monthly CTC to treat as Basic (default: 50)
  //   month           — 1-12 (for PT calculation)
  //   gender          — 'Male' | 'Female' (for PT exemption)
  //
  // Logic (CFO Formula):
  //   Special Allowance = Monthly CTC − (Basic + HRA + Employer PF + Employer ESIC + Gratuity)
  //   This guarantees zero CTC mismatch.
  // ================================================================
  // ================================================================
  // CTC BREAKUP CALCULATOR — Zero-mismatch reverse CTC engine
  // POST /api/payroll/calculate-ctc-breakup
  //
  // Inputs:
  //   annualCtc       — Annual Cost to Company (₹)
  //   pfCeilingMode   — '15000' | '25000' | 'ACTUAL'
  //   hraType         — 'METRO' (50% of basic) | 'NON_METRO' (40% of basic)
  //   basicPercent    — % of monthly CTC to treat as Basic (default: 50)
  //   month           — 1-12 (for PT calculation)
  //   gender          — 'Male' | 'Female' (for PT exemption)
  // ================================================================
  calculateCtcBreakup(req, res) {
    try {
      const {
        annualCtc,
        pfCeilingMode = "15000",
        hraType = "METRO",
        basicPercent = 50,
        month = new Date().getMonth() + 1,
        gender = "Male",
      } = req.body;

      const annual = Math.max(0, Number(annualCtc) || 0);
      if (annual <= 0) {
        return res.status(400).json({ success: false, error: "annualCtc must be a positive number" });
      }

      const result = ctcReconciliationEngine.decomposeAnnualCtc({
        annualCtc: annual,
        pfCeilingMode,
        hraType,
        basicPercent,
        month,
        gender,
      });

      if (!result.isValid && result.error) {
        return res.status(400).json({ success: false, error: result.error, discrepancies: result.discrepancies });
      }

      // Format response maintaining backward compatibility for existing UI
      const basicItem = result.earningsBreakdown.find((i) => i.code === "BASIC");
      const hraItem = result.earningsBreakdown.find((i) => i.code === "HRA");
      const specialItem = result.earningsBreakdown.find((i) => i.code === "SPECIAL_ALLOWANCE");

      const pfErItem = result.employerCostsBreakdown.find((i) => i.code === "PF_EMPLOYER");
      const esicErItem = result.employerCostsBreakdown.find((i) => i.code === "ESIC_EMPLOYER");
      const gratuityItem = result.employerCostsBreakdown.find((i) => i.code === "GRATUITY_PROVISION" || i.code === "GRATUITY");

      const pfEeItem = result.employeeDeductionsBreakdown.find((i) => i.code === "PF_EMPLOYEE");
      const esicEeItem = result.employeeDeductionsBreakdown.find((i) => i.code === "ESIC_EMPLOYEE");
      const ptItem = result.employeeDeductionsBreakdown.find((i) => i.code === "PT_MAHARASHTRA");
      const tdsItem = result.employeeDeductionsBreakdown.find((i) => i.code === "TDS");

      const pfData = statutoryRulesService.calculateEPF(basicItem?.monthly || 0, pfCeilingMode);

      return res.json({
        success: true,
        data: {
          inputs: {
            annualCtc: annual,
            monthlyCtc: result.summary.monthlyCtc,
            pfCeilingMode,
            hraType,
            basicPercent,
          },
          earnings: {
            basic: basicItem?.monthly || 0,
            hra: hraItem?.monthly || 0,
            specialAllowance: specialItem?.monthly || 0,
            grossPay: result.summary.monthlyGross,
          },
          employeeDeductions: {
            providentFund: pfEeItem?.monthly || 0,
            esic: esicEeItem?.monthly || 0,
            professionalTax: ptItem?.monthly || 0,
            tds: tdsItem?.monthly || 0,
            totalDeductions: (pfEeItem?.monthly || 0) + (esicEeItem?.monthly || 0) + (ptItem?.monthly || 0) + (tdsItem?.monthly || 0),
          },
          employerContributions: {
            providentFund: pfErItem?.monthly || 0,
            esic: esicErItem?.monthly || 0,
            gratuity: gratuityItem?.monthly || 0,
            totalBurden: (pfErItem?.monthly || 0) + (esicErItem?.monthly || 0) + (gratuityItem?.monthly || 0),
          },
          pfBreakdown: {
            pfWage: pfData.pfWage,
            wageCeiling: pfData.wageCeiling,
            employeePF: pfData.employeePF,
            employerEPS: pfData.employerEPS,
            employerEPF: pfData.employerEPF,
            employerEDLI: pfData.employerEDLI,
            employerAdmin: pfData.employerAdmin,
            isCapped: pfData.isCapped,
            complianceFlag: pfData.complianceFlag,
          },
          summary: result.summary,
          reconciliation: {
            approvedAnnualCtc: result.approvedAnnualCtc,
            reconstructedAnnualCtc: result.reconstructedAnnualCtc,
            varianceAmount: result.varianceAmount,
            validationStatus: result.validationStatus,
            explanation: result.varianceExplanation,
            discrepancies: result.discrepancies,
            policyFlags: result.policyFlags,
          },
        },
      });
    } catch (err) {
      console.error("Error in calculateCtcBreakup:", err);
      res.status(500).json({ success: false, error: "CTC breakup calculation failed" });
    }
  }

  // ================================================================
  // FULL CTC RECONCILIATION REPORT (Audit endpoint)
  // POST /api/payroll/reconcile-ctc
  // Audits employee assignment or arbitrary CTC breakdown
  // ================================================================
  async reconcileCtc(req, res) {
    try {
      const { employeeId, annualCtc, pfCeilingMode, basicPercent, hraType } = req.body;

      if (employeeId) {
        // Forward audit of existing employee assignment
        const empRes = await pool.query(
          `SELECT e.*, esa.ctc_annual, esa.base_monthly_salary, esa.structure_id
           FROM employees e
           JOIN employee_salary_assignments esa ON esa.employee_id = e.employee_id AND esa.is_active = TRUE
           WHERE e.employee_id = $1`,
          [employeeId]
        );
        if (empRes.rows.length === 0) {
          return res.status(404).json({ success: false, error: "Employee or active salary assignment not found" });
        }
        const emp = empRes.rows[0];
        const itemsRes = await pool.query(
          `SELECT ssi.*, pc.code, pc.name, pc.type, pc.calculation_type
           FROM salary_structure_items ssi
           JOIN payroll_components pc ON pc.id = ssi.component_id
           WHERE ssi.structure_id = $1 AND ssi.is_active = TRUE`,
          [emp.structure_id]
        );
        const report = ctcReconciliationEngine.reconcileEmployeeAssignment(emp, emp, itemsRes.rows);
        return res.json({ success: true, data: report });
      }

      // Reverse CTC decomposition report
      const annual = Number(annualCtc) || 0;
      const report = ctcReconciliationEngine.decomposeAnnualCtc({
        annualCtc: annual,
        pfCeilingMode,
        basicPercent,
        hraType,
      });

      res.json({ success: true, data: report });
    } catch (err) {
      console.error("Error in reconcileCtc:", err);
      res.status(500).json({ success: false, error: "CTC reconciliation audit failed" });
    }
  }

  // ================================================================
  // PAYROLL PILOT: KREDILY SHADOW RUN COMPARISON
  // POST /api/payroll/pilot/kredily-compare
  // Compares anonymized Kredily payroll export against PatilOne slips
  // ================================================================
  async pilotCompareKredily(req, res) {
    try {
      const { runId, month, year, kredilyRecords = [], patilOneRecords = [] } = req.body || {};

      if (!Array.isArray(kredilyRecords) || kredilyRecords.length === 0) {
        return res.status(400).json({ success: false, error: "kredilyRecords array is required" });
      }

      let slips = Array.isArray(patilOneRecords) && patilOneRecords.length > 0 ? patilOneRecords : [];
      if (slips.length === 0 && runId) {
        const slipsRes = await pool.query(
          `SELECT ss.*, e.employee_code, e.first_name, e.last_name
           FROM salary_slips ss
           JOIN employees e ON e.employee_id = ss.employee_id
           WHERE ss.payroll_run_id = $1`,
          [runId]
        );
        slips = slipsRes.rows;
      } else if (slips.length === 0 && month && year) {
        const slipsRes = await pool.query(
          `SELECT ss.*, e.employee_code, e.first_name, e.last_name
           FROM salary_slips ss
           JOIN employees e ON e.employee_id = ss.employee_id
           WHERE ss.month = $1 AND ss.year = $2`,
          [month, year]
        );
        slips = slipsRes.rows;
      }

      if (slips.length === 0) {
        if (!isDemoMode()) {
          return res.status(404).json({
            success: false,
            error: "No PatilOne salary slips found for the specified runId or month/year.",
          });
        }
        slips = MOCK_PAYROLL.slips;
      }

      const report = payrollPilotService.comparePayrollRuns(slips, kredilyRecords);
      res.json({ success: true, data: report });
    } catch (err) {
      if (isDemoMode()) {
        console.warn("[PayrollController] pilotCompareKredily demo fallback:", err.message);
        const report = payrollPilotService.comparePayrollRuns(MOCK_PAYROLL.slips, req.body?.kredilyRecords || []);
        return res.json({ success: true, data: report });
      }
      console.error("Error in pilotCompareKredily:", err);
      res.status(err.code === "22P02" ? 400 : 500).json({ success: false, error: "Kredily pilot comparison failed" });
    }
  }
}

export default new PayrollController();
