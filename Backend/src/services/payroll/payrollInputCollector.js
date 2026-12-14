// Backend/src/services/payroll/payrollInputCollector.js
import pool from "../../config/database.js";

function toDateYmd(value) {
  if (!value) return null;
  if (value instanceof Date) {
    if (Number.isNaN(value.getTime())) return null;
    const y = value.getFullYear();
    const m = String(value.getMonth() + 1).padStart(2, "0");
    const d = String(value.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }
  const match = String(value).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? `${match[1]}-${match[2]}-${match[3]}` : null;
}

function ymdToUtcDayMs(ymd) {
  const [y, m, d] = ymd.split("-").map(Number);
  return Date.UTC(y, m - 1, d);
}

function countScheduledWorkingDaysForMonth(year, month, holidayYmdSet) {
  const lastDay = new Date(year, month, 0).getDate();
  let count = 0;
  for (let day = 1; day <= lastDay; day++) {
    const dow = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
    if (dow === 0) continue; // Sunday weekly off
    const ymd = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    if (holidayYmdSet && holidayYmdSet.has(ymd)) continue;
    count += 1;
  }
  return Math.max(1, count);
}

/**
 * Payroll Input Collector
 * Aggregates all live data from Shende Industries Portal:
 * - Active employees & compensation assignments
 * - Approved leaves (Paid vs LOP)
 * - Daily timesheets (logged & approved hours)
 * - Approved expense reimbursements
 */
class PayrollInputCollector {
  /**
   * Collect payroll inputs for a given month and year
   *
   * @param {Number} month (1-12)
   * @param {Number} year (e.g. 2026)
   * @param {String} departmentId Optional filter
   */
  async collectInputs(month, year, departmentId = null) {
    const startDate = `${year}-${String(month).padStart(2, "0")}-01`;
    // Last day of month
    const lastDay = new Date(year, month, 0).getDate();
    const endDate = `${year}-${String(month).padStart(2, "0")}-${String(lastDay).padStart(2, "0")}`;

    // 1. Fetch active employees with effective salary structure assignment
    let empQuery = `
      SELECT 
        e.employee_id,
        e.employee_code,
        e.first_name,
        e.last_name,
        e.email,
        e.gender,
        e.department,
        d.name AS department_name,
        e.designation,
        e.doj,
        e.separation_date,
        COALESCE(e.pan_number, esp.pan_number) AS pan_number,
        e.bank_name,
        e.bank_account_no,
        e.ifsc_code,
        COALESCE(e.uan_number, esp.uan_number) AS uan_number,
        e.pf_number,
        COALESCE(e.esi_number, esp.esic_ip_number) AS esi_number,
        e.tax_regime,
        e.assessment_year,
        e.ytd_tax_deducted,
        e.payment_mode,
        e.location_policy_id,
        e.calculation_mode,
        e.target_net_monthly,
        e.approved_annual_ctc,
        COALESCE(esp.pf_member_joined_after_sep_2014, e.pf_member_joined_after_sep_2014, TRUE) AS pf_member_joined_after_sep_2014,
        esp.eps_eligible_override,
        COALESCE(esp.esic_enrolled_in_current_period, e.esic_enrolled_in_current_period, FALSE) AS esic_enrolled_in_current_period,
        COALESCE(esp.vpf_percent, e.vpf_percent, 0) AS vpf_percent,
        esa.id AS assignment_id,
        esa.structure_id,
        ss.name AS structure_name,
        ss.code AS structure_code,
        esa.base_monthly_salary,
        esa.ctc_annual,
        esa.from_date AS assignment_from_date
      FROM employees e
      LEFT JOIN departments d ON d.id = e.department
      LEFT JOIN employee_statutory_profiles esp ON esp.employee_id = e.employee_id
      LEFT JOIN LATERAL (
        SELECT * FROM employee_salary_assignments
        WHERE employee_id = e.employee_id
          AND is_active = TRUE
          AND from_date <= $2
          AND (to_date IS NULL OR to_date >= $1)
        ORDER BY from_date DESC
        LIMIT 1
      ) esa ON TRUE
      LEFT JOIN salary_structures ss ON ss.id = esa.structure_id
      WHERE e.is_active = TRUE
        AND e.doj <= $2
        AND (e.separation_date IS NULL OR e.separation_date >= $1)
    `;

    const empParams = [startDate, endDate];
    if (departmentId) {
      empQuery += ` AND e.department = $3`;
      empParams.push(departmentId);
    }
    empQuery += ` ORDER BY e.employee_code ASC`;

    const empResult = await pool.query(empQuery, empParams);
    const employees = empResult.rows;

    if (employees.length === 0) {
      return {
        month,
        year,
        startDate,
        endDate,
        totalCalendarDays: lastDay,
        employeeCount: 0,
        employees: [],
      };
    }

    const employeeIds = employees.map((e) => e.employee_id);
    const policyIds = [...new Set(employees.map((e) => e.location_policy_id).filter(Boolean))];

    // 2. Fetch all salary structure items, location policies, and holidays in batch
    const structureIds = [...new Set(employees.map((e) => e.structure_id).filter(Boolean))];
    let structureItemsMap = {};
    const policiesById = {};

    if (structureIds.length > 0) {
      const itemsRes = await pool.query(
        `SELECT 
           ssi.structure_id,
           ssi.component_id,
           ssi.calculation_type,
           ssi.percentage_or_amount,
           ssi.formula,
           pc.code,
           pc.name,
           pc.type,
           pc.depends_on_payment_days,
           pc.is_statutory,
           pc.is_tax_applicable,
           pc.display_order
         FROM salary_structure_items ssi
         JOIN payroll_components pc ON pc.id = ssi.component_id
         WHERE ssi.structure_id = ANY($1::int[]) AND ssi.is_active = TRUE AND pc.is_active = TRUE
         ORDER BY pc.display_order ASC`,
        [structureIds]
      );

      for (const item of itemsRes.rows) {
        if (!structureItemsMap[item.structure_id]) {
          structureItemsMap[item.structure_id] = [];
        }
        structureItemsMap[item.structure_id].push(item);
      }
    }

    if (policyIds.length > 0) {
      const polRes = await pool.query(
        `SELECT * FROM payroll_location_policies
         WHERE id = ANY($1::uuid[]) AND is_active = TRUE`,
        [policyIds]
      );
      for (const pol of polRes.rows) {
        policiesById[pol.id] = pol;
      }
    }

    const holidaysRes = await pool.query(
      `SELECT holiday_date, applicable_states, applicable_policy_ids
       FROM company_holidays
       WHERE holiday_date BETWEEN $1 AND $2`,
      [startDate, endDate]
    );
    const holidays = holidaysRes.rows.map((h) => ({
      ymd: toDateYmd(h.holiday_date),
      states: Array.isArray(h.applicable_states) ? h.applicable_states : ["ALL"],
      policyIds: Array.isArray(h.applicable_policy_ids) ? h.applicable_policy_ids.map(String) : [],
    })).filter((h) => Boolean(h.ymd));

    // 3. Fetch approved leaves overlapping the period (clip multi-month ranges to [startDate, endDate])
    const leavesRes = await pool.query(
      `SELECT 
         lr.employee_id,
         lr.total_days,
         lr.start_date,
         lr.end_date,
         lt.is_paid,
         lt.code AS leave_type_code,
         lt.name AS leave_type_name
       FROM leave_requests lr
       JOIN leave_types lt ON lt.id = lr.leave_type_id
       WHERE lr.status = 'Approved'
         AND lr.employee_id = ANY($3::uuid[])
         AND lr.start_date <= $2
         AND lr.end_date >= $1`,
      [startDate, endDate, employeeIds]
    );

    const periodStartMs = ymdToUtcDayMs(startDate);
    const periodEndMs = ymdToUtcDayMs(endDate);
    const leavesByEmp = {};
    for (const leave of leavesRes.rows) {
      if (!leavesByEmp[leave.employee_id]) {
        leavesByEmp[leave.employee_id] = { paidDays: 0, lwpDays: 0, leaves: [] };
      }
      leavesByEmp[leave.employee_id].leaves.push(leave);
      const lStartYmd = toDateYmd(leave.start_date);
      const lEndYmd = toDateYmd(leave.end_date);
      let days = Number(leave.total_days) || 0;
      if (lStartYmd && lEndYmd) {
        const lStartMs = ymdToUtcDayMs(lStartYmd);
        const lEndMs = ymdToUtcDayMs(lEndYmd);
        const clippedStart = Math.max(lStartMs, periodStartMs);
        const clippedEnd = Math.min(lEndMs, periodEndMs);
        const overlapCalendarDays = clippedEnd >= clippedStart
          ? Math.floor((clippedEnd - clippedStart) / 86400000) + 1
          : 0;
        const totalSpanDays = Math.max(1, Math.floor((lEndMs - lStartMs) / 86400000) + 1);
        if (lStartMs < periodStartMs || lEndMs > periodEndMs) {
          days = Math.min(days, overlapCalendarDays);
          if (days > 0 && totalSpanDays > days && (Number(leave.total_days) || 0) < totalSpanDays) {
            // Preserve fractional half-day / working-day ratio if leave spanned non-working days
            days = Number(((Number(leave.total_days) || 0) * (overlapCalendarDays / totalSpanDays)).toFixed(2));
          }
        }
      }
      if (leave.is_paid) {
        leavesByEmp[leave.employee_id].paidDays += days;
      } else {
        leavesByEmp[leave.employee_id].lwpDays += days;
      }
    }

    // 4. Fetch approved daily timesheet hours (stored in minutes in daily_timesheet_entries)
    const timesheetRes = await pool.query(
      `SELECT 
         employee_id,
         COUNT(entry_id) AS total_entries,
         COUNT(DISTINCT entry_date) AS timesheet_days,
         ROUND(COALESCE(SUM(total_hours) / 60.0, 0), 2) AS total_hours,
         ROUND(COALESCE(SUM(billable_hours) / 60.0, 0), 2) AS billable_hours
       FROM daily_timesheet_entries
       WHERE entry_date BETWEEN $1 AND $2
         AND employee_id = ANY($3::uuid[])
         AND status IN (
           SELECT id FROM timesheet_status
           WHERE LOWER(name) IN ('approved', 'admin_approved', 'manager_approved', 'locked')
         )
       GROUP BY employee_id`,
      [startDate, endDate, employeeIds]
    );

    const timesheetByEmp = {};
    for (const ts of timesheetRes.rows) {
      timesheetByEmp[ts.employee_id] = {
        totalHours: Number(ts.total_hours) || 0,
        billableHours: Number(ts.billable_hours) || 0,
        entries: Number(ts.total_entries) || 0,
        timesheetDays: Number(ts.timesheet_days) || 0,
      };
    }

    // 5. Fetch approved expense reimbursements ready for payout (include exact claimIds)
    const expenseRes = await pool.query(
      `SELECT 
         id,
         employee_id,
         category,
         amount,
         receipt_url,
         expense_date
       FROM expense_claims
       WHERE status = 'Approved'
         AND reimbursement_status IN ('Unpaid', 'Processing')
         AND paid_in_payroll_run_id IS NULL
         AND employee_id = ANY($2::uuid[])
         AND expense_date <= $1`,
      [endDate, employeeIds]
    );

    const expenseByEmp = {};
    for (const exp of expenseRes.rows) {
      if (!expenseByEmp[exp.employee_id]) {
        expenseByEmp[exp.employee_id] = {
          totalReimbursement: 0,
          nonTaxableReimbursement: 0,
          taxableReimbursement: 0,
          claimCount: 0,
          claimIds: [],
          claims: [],
        };
      }
      const amt = Number(exp.amount) || 0;
      const hasReceipt = Boolean(exp.receipt_url && exp.receipt_url.trim().length > 0);
      const isExemptCategory = ["Travel", "Accommodation", "Equipment", "Client Entertainment", "Meals"].includes(exp.category);
      const isTaxable = !hasReceipt || !isExemptCategory;

      expenseByEmp[exp.employee_id].totalReimbursement += amt;
      expenseByEmp[exp.employee_id].claimCount += 1;
      expenseByEmp[exp.employee_id].claimIds.push(exp.id);
      expenseByEmp[exp.employee_id].claims.push({ id: exp.id, amount: amt, isTaxable });

      if (isTaxable) {
        expenseByEmp[exp.employee_id].taxableReimbursement += amt;
      } else {
        expenseByEmp[exp.employee_id].nonTaxableReimbursement += amt;
      }
    }

    // 6. Fetch prior finalized/paid TDS deducted in the current Indian FY (Apr..prev month)
    const fyStartYear = month >= 4 ? year : year - 1;
    const fyStartPeriod = fyStartYear * 100 + 4;
    const currentPeriod = year * 100 + month;
    const ytdTdsRes = await pool.query(
      `SELECT
         ss.employee_id,
         COALESCE(SUM(ssi.amount), 0) AS ytd_tds
       FROM salary_slips ss
       JOIN payroll_runs pr ON pr.id = ss.payroll_run_id
       JOIN salary_slip_items ssi ON ssi.salary_slip_id = ss.id
       WHERE ss.employee_id = ANY($1::uuid[])
         AND pr.status IN ('FINALIZED', 'PAID')
         AND (pr.year * 100 + pr.month) >= $2
         AND (pr.year * 100 + pr.month) < $3
         AND ssi.component_code = 'TDS'
       GROUP BY ss.employee_id`,
      [employeeIds, fyStartPeriod, currentPeriod]
    );
    const ytdTdsByEmp = {};
    for (const row of ytdTdsRes.rows) {
      ytdTdsByEmp[row.employee_id] = Number(row.ytd_tds) || 0;
    }

    // Combine all inputs per employee
    const employeePackets = employees.map((emp) => {
      const leaveInfo = leavesByEmp[emp.employee_id] || { paidDays: 0, lwpDays: 0, leaves: [] };
      const tsInfo = timesheetByEmp[emp.employee_id] || { totalHours: 0, billableHours: 0, entries: 0, timesheetDays: 0 };
      const expInfo = expenseByEmp[emp.employee_id] || {
        totalReimbursement: 0,
        nonTaxableReimbursement: 0,
        taxableReimbursement: 0,
        claimCount: 0,
        claimIds: [],
        claims: [],
      };
      const structureItems = structureItemsMap[emp.structure_id] || [];
      const locationPolicy = emp.location_policy_id ? policiesById[emp.location_policy_id] || null : null;
      const workingDaysMode = locationPolicy?.working_days_mode || "CALENDAR_DAYS";
      const policyState = locationPolicy?.state_code || "MH";
      const applicableHolidays = new Set(
        holidays
          .filter((h) => {
            const stateMatch = h.states.includes("ALL") || h.states.includes(policyState);
            const policyMatch = h.policyIds.length === 0 || (locationPolicy && h.policyIds.includes(String(locationPolicy.id)));
            return stateMatch && policyMatch;
          })
          .map((h) => h.ymd)
      );
      const scheduledWorkingDays = countScheduledWorkingDaysForMonth(year, month, applicableHolidays);
      const totalWorkingDays = workingDaysMode === "FIXED_26_DAYS"
        ? 26
        : workingDaysMode === "SCHEDULED_WORKING_DAYS"
          ? scheduledWorkingDays
          : lastDay;

      const priorSlipsTds = ytdTdsByEmp[emp.employee_id];
      const effectiveYtdTds = priorSlipsTds !== undefined
        ? priorSlipsTds
        : emp.ytd_tax_deducted !== undefined && emp.ytd_tax_deducted !== null
          ? Number(emp.ytd_tax_deducted)
          : undefined;

      return {
        employee: {
          ...emp,
          ytd_tax_deducted: effectiveYtdTds,
        },
        locationPolicy,
        assignment: {
          id: emp.assignment_id,
          structureId: emp.structure_id,
          structureName: emp.structure_name,
          structureCode: emp.structure_code,
          base_monthly_salary: Number(emp.base_monthly_salary) || 0,
          ctc_annual: Number(emp.ctc_annual) || 0,
          calculation_mode: emp.calculation_mode,
          target_net_monthly: emp.target_net_monthly != null ? Number(emp.target_net_monthly) : null,
          approved_annual_ctc: emp.approved_annual_ctc != null ? Number(emp.approved_annual_ctc) : null,
          is_post_2014_joiner_above_cap: Boolean(emp.pf_member_joined_after_sep_2014),
          eps_eligible_override: emp.eps_eligible_override,
          is_covered_in_current_esic_period: Boolean(emp.esic_enrolled_in_current_period),
          vpf_percent: Number(emp.vpf_percent) || 0,
        },
        structureItems,
        attendance: {
          totalWorkingDays: lastDay,
          denominatorWorkingDays: totalWorkingDays,
          workingDaysMode,
          scheduledWorkingDays,
          holidaySet: [...applicableHolidays],
          lwpDays: leaveInfo.lwpDays,
          paidLeaveDays: leaveInfo.paidDays,
          timesheetHours: tsInfo.totalHours,
          billableHours: tsInfo.billableHours,
          timesheetDays: tsInfo.timesheetDays,
        },
        reimbursements: expInfo.nonTaxableReimbursement,
        taxableReimbursements: expInfo.taxableReimbursement,
        totalReimbursements: expInfo.totalReimbursement,
        claimCount: expInfo.claimCount,
        claimIds: expInfo.claimIds,
      };
    });

    return {
      month,
      year,
      startDate,
      endDate,
      totalCalendarDays: lastDay,
      employeeCount: employeePackets.length,
      employees: employeePackets,
    };
  }
}

export default new PayrollInputCollector();
