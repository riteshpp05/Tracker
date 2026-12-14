// Backend/src/services/payroll/payrollCalculationEngine.js
import statutoryRulesService from "./statutoryRulesService.js";
import ctcReconciliationEngine from "./ctcReconciliationEngine.js";

const SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function parseYmdParts(value) {
  if (!value) return null;
  if (value instanceof Date) {
    if (Number.isNaN(value.getTime())) return null;
    return [value.getFullYear(), value.getMonth() + 1, value.getDate()];
  }
  const match = String(value).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (match) {
    return [Number(match[1]), Number(match[2]), Number(match[3])];
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return null;
  return [parsed.getFullYear(), parsed.getMonth() + 1, parsed.getDate()];
}

function ymdToInt(y, m, d) {
  return y * 10000 + m * 100 + d;
}

function countScheduledWorkingDaysBetween(year, month, startDay, endDay, holidaySet) {
  if (endDay < startDay) return 0;
  let count = 0;
  for (let day = startDay; day <= endDay; day++) {
    const dow = new Date(Date.UTC(year, month - 1, day)).getUTCDay();
    if (dow === 0) continue; // Sunday off
    const ymd = `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    if (holidaySet && holidaySet.has(ymd)) continue;
    count += 1;
  }
  return count;
}

/**
 * Deterministic Payroll Calculation Engine
 * Pure math & rule application. Isolated from database and HTTP layers.
 */
class PayrollCalculationEngine {
  /**
   * Safe round to nearest whole rupee
   */
  round(amount) {
    return Math.round(Number(amount) || 0);
  }

  /**
   * Safe decimal to 2 decimal places
   */
  toDecimal2(amount) {
    return Number((Number(amount) || 0).toFixed(2));
  }

  /**
   * Convert number to Indian Currency words (Rupees & Paise)
   * Handles Lakhs, Crores, Thousands natively.
   */
  numberToIndianWords(num) {
    const n = Math.round(Number(num) || 0);
    if (n === 0) return "Rupees Zero Only";
    if (n < 0) return "Minus " + this.numberToIndianWords(Math.abs(n));

    const ones = [
      "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
      "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
      "Seventeen", "Eighteen", "Nineteen",
    ];
    const tens = [
      "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety",
    ];

    function convertGroup(val) {
      let str = "";
      if (val >= 100) {
        str += ones[Math.floor(val / 100)] + " Hundred ";
        val %= 100;
      }
      if (val >= 20) {
        const t = Math.floor(val / 10);
        const u = val % 10;
        if (u > 0) {
          str += tens[t] + "-" + ones[u] + " ";
        } else {
          str += tens[t] + " ";
        }
      } else if (val > 0) {
        str += ones[val] + " ";
      }
      return str.trim();
    }

    let remaining = n;
    let parts = [];

    // Crores (10,000,000)
    if (remaining >= 10000000) {
      const crore = Math.floor(remaining / 10000000);
      parts.push(convertGroup(crore) + " Crore");
      remaining %= 10000000;
    }

    // Lakhs (100,000)
    if (remaining >= 100000) {
      const lakh = Math.floor(remaining / 100000);
      parts.push(convertGroup(lakh) + " Lakh");
      remaining %= 100000;
    }

    // Thousands (1,000)
    if (remaining >= 1000) {
      const thousand = Math.floor(remaining / 1000);
      parts.push(convertGroup(thousand) + " Thousand");
      remaining %= 1000;
    }

    // Hundreds & units
    if (remaining > 0) {
      parts.push(convertGroup(remaining));
    }

    return "Rupees " + parts.join(" ").replace(/\s+/g, " ").trim() + " Only";
  }

  /**
   * Calculate single employee's monthly salary slip
   *
   * @param {Object} params
   * @param {Object} params.employee Employee object (id, code, name, gender, tax_regime, doj, separation_date)
   * @param {Object} params.assignment Employee salary assignment (base_monthly_salary, ctc_annual)
   * @param {Array}  params.structureItems Components linked to salary structure
   * @param {Number} [params.totalWorkingDays=30] Calendar days in month (e.g. 30 or 31)
   * @param {String} [params.prorationBasis='CALENDAR_DAYS'] 'CALENDAR_DAYS' | 'SCHEDULED_WORKING_DAYS'
   * @param {Number} [params.scheduledWorkingDays] Days excluding weekly offs & holidays (e.g. 22 or 26)
   * @param {Boolean} [params.isHourly=false] If true, prorates by timesheet hours vs standard hours
   * @param {Number} [params.standardMonthlyHours=160] Standard target hours for hourly compensation
   * @param {Number} [params.lwpDays=0] Unpaid leave / Loss of Pay days
   * @param {Number} [params.reimbursements=0] Non-taxable approved business expense claims
   * @param {Number} [params.taxableReimbursements=0] Taxable expense reimbursements (no receipt / taxable perquisite)
   * @param {Number} [params.month=1] Payroll month (1-12)
   * @param {Number} [params.year=2026] Payroll year (e.g. 2026)
   * @param {String} [params.joinDate] ISO date string if employee joined mid-month
   * @param {String} [params.exitDate] ISO date string if employee left mid-month
   */
  calculateSalarySlip({
    employee,
    assignment,
    structureItems = [],
    locationPolicy = null,
    totalWorkingDays = 30,
    prorationBasis = "CALENDAR_DAYS",
    scheduledWorkingDays = null,
    holidaySet = null,
    isHourly = false,
    standardMonthlyHours = 160,
    lwpDays = 0,
    timesheetHours = 0,
    timesheetDays = 0,
    reimbursements = 0,
    taxableReimbursements = 0,
    month = 1,
    year = 2026,
    additionalEarnings = [],
    additionalDeductions = [],
    joinDate = null,
    exitDate = null,
  }) {
    const monthNum = Math.min(12, Math.max(1, Number(month) || 1));
    const yearNum = Number(year) || 2026;
    const calendarDays = Math.max(1, Number(totalWorkingDays) || 30);
    const effectiveBasis = locationPolicy?.working_days_mode || prorationBasis || "CALENDAR_DAYS";
    const denominatorDays =
      effectiveBasis === "SCHEDULED_WORKING_DAYS" && scheduledWorkingDays
        ? Math.max(1, Number(scheduledWorkingDays))
        : effectiveBasis === "FIXED_26_DAYS"
          ? 26
          : calendarDays;

    // ── Timezone-safe mid-month joiner / leaver / non-active proration ──────
    const periodStartInt = ymdToInt(yearNum, monthNum, 1);
    const periodEndInt = ymdToInt(yearNum, monthNum, calendarDays);
    let startDay = 1;
    let endDay = calendarDays;
    let eligibleCalendarDays = calendarDays;
    let joinedMidMonthDay = null;
    let exitedMidMonthDay = null;

    const resolvedJoinDate = joinDate || employee?.doj;
    const joinParts = parseYmdParts(resolvedJoinDate);
    if (joinParts) {
      const joinInt = ymdToInt(...joinParts);
      if (joinInt > periodEndInt) {
        eligibleCalendarDays = 0;
        startDay = calendarDays + 1;
      } else if (joinInt > periodStartInt) {
        startDay = Math.min(calendarDays, Math.max(1, joinParts[2]));
        joinedMidMonthDay = startDay;
      }
    }

    const resolvedExitDate = exitDate || employee?.separation_date;
    const exitParts = parseYmdParts(resolvedExitDate);
    if (exitParts) {
      const exitInt = ymdToInt(...exitParts);
      if (exitInt < periodStartInt) {
        eligibleCalendarDays = 0;
        endDay = 0;
      } else if (exitInt < periodEndInt) {
        endDay = Math.min(calendarDays, Math.max(1, exitParts[2]));
        exitedMidMonthDay = endDay;
      }
    }

    if (eligibleCalendarDays > 0) {
      eligibleCalendarDays = Math.max(0, endDay - startDay + 1);
    }

    const holidayYmdSet = holidaySet instanceof Set
      ? holidaySet
      : Array.isArray(holidaySet)
        ? new Set(holidaySet)
        : null;

    let eligibleWorkingDays;
    if (eligibleCalendarDays === 0) {
      eligibleWorkingDays = 0;
    } else if (effectiveBasis === "SCHEDULED_WORKING_DAYS" && scheduledWorkingDays) {
      if (startDay === 1 && endDay === calendarDays) {
        eligibleWorkingDays = denominatorDays;
      } else if (holidayYmdSet) {
        eligibleWorkingDays = Math.min(
          denominatorDays,
          countScheduledWorkingDaysBetween(yearNum, monthNum, startDay, endDay, holidayYmdSet)
        );
      } else {
        eligibleWorkingDays = Math.round(denominatorDays * (eligibleCalendarDays / calendarDays));
      }
    } else if (effectiveBasis === "FIXED_26_DAYS") {
      eligibleWorkingDays =
        startDay === 1 && endDay === calendarDays
          ? 26
          : Math.min(26, Math.round(26 * (eligibleCalendarDays / calendarDays)));
    } else {
      eligibleWorkingDays = eligibleCalendarDays;
    }

    const workingDays = denominatorDays;
    const lwp = Math.min(eligibleWorkingDays, Math.max(0, Number(lwpDays) || 0));
    const paymentDays = Math.max(0, eligibleWorkingDays - lwp);

    // Proration factor: Salaried vs Hourly
    let prorationFactor;
    if (isHourly) {
      const loggedHours = Math.max(0, Number(timesheetHours) || 0);
      const targetHours = Math.max(1, Number(standardMonthlyHours) || 160);
      prorationFactor = loggedHours / targetHours;
    } else {
      prorationFactor = eligibleWorkingDays === 0
        ? 0
        : workingDays > 0
          ? paymentDays / workingDays
          : 1;
    }

    // Build proration note for transparency
    const prorationNote = (() => {
      const parts = [];
      if (isHourly) {
        parts.push(`Hourly policy: ${Number(timesheetHours) || 0}/${standardMonthlyHours} hrs`);
      } else {
        if (eligibleCalendarDays === 0) {
          parts.push("Not active in pay period");
        } else {
          if (joinedMidMonthDay !== null) {
            parts.push(`Joined ${joinedMidMonthDay} ${SHORT_MONTHS[monthNum - 1]}`);
          }
          if (exitedMidMonthDay !== null) {
            parts.push(`Last day ${exitedMidMonthDay} ${SHORT_MONTHS[monthNum - 1]}`);
          }
        }
        if (lwp > 0) parts.push(`${lwp} LOP day(s)`);
      }
      return parts.length > 0 ? parts.join(", ") : "Full attendance";
    })();

    const complianceAdvisories = [];
    const baseMonthlySalary = Number(assignment?.base_monthly_salary) || 0;
    let effectiveStructureItems = Array.isArray(structureItems) ? structureItems : [];
    let resolvedUnproratedBasic = baseMonthlySalary;

    // Mode A Net-to-CTC decomposition when employee uses Location Policy without custom structure items
    if (
      effectiveStructureItems.length === 0 &&
      locationPolicy &&
      assignment?.calculation_mode === "MODE_A_NET_TO_CTC" &&
      Number(assignment?.target_net_monthly) > 0
    ) {
      const decomposed = ctcReconciliationEngine.decomposeFromNetSalary({
        netSalary: Number(assignment.target_net_monthly),
        policy: locationPolicy,
        month: monthNum,
        gender: employee?.gender || "Male",
        useGrossForPt: true,
      });
      const compMap = decomposed.earnings || {};
      resolvedUnproratedBasic = Number(compMap.basic) || baseMonthlySalary;
      const derivedItems = [
        { code: "DA", name: "Dearness Allowance", type: "EARNING", val: compMap.da, dep: true },
        { code: "HRA", name: "House Rent Allowance", type: "EARNING", val: compMap.hra, dep: true },
        { code: "WASHING_ALLOWANCE", name: "Washing Allowance", type: "EARNING", val: compMap.washing, dep: true },
        { code: "EDUCATION_ALLOWANCE", name: "Education Allowance", type: "EARNING", val: compMap.education, dep: true },
        { code: "CONVEYANCE", name: "Conveyance Allowance", type: "EARNING", val: compMap.conveyance, dep: true },
        { code: "MEDICAL_ALLOWANCE", name: "Medical Allowance", type: "EARNING", val: compMap.medical, dep: true },
        { code: "BOOKS_PERIODICALS", name: "Books & Periodicals", type: "EARNING", val: compMap.books, dep: true },
        { code: "SPECIAL_ALLOWANCE", name: "Special Allowance", type: "EARNING", val: compMap.otherAllowance, dep: true },
      ]
        .filter((d) => Number(d.val) > 0)
        .map((d) => ({
          code: d.code,
          name: d.name,
          type: d.type,
          calculation_type: "FIXED_AMOUNT",
          percentage_or_amount: Number(d.val),
          depends_on_payment_days: d.dep,
          is_statutory: false,
          description: `Policy-derived component (${locationPolicy.code})`,
        }));
      effectiveStructureItems = derivedItems;
    }

    const ctcAnnual = Number(assignment?.ctc_annual) || (resolvedUnproratedBasic * 12);

    // Track computed line items
    const earningsItems = [];
    const deductionItems = [];
    const employerContributionItems = [];

    // 1. Calculate Earnings
    const unproratedBasic = resolvedUnproratedBasic;
    const proratedBasic = this.round(unproratedBasic * prorationFactor);

    // Add Basic line item
    earningsItems.push({
      componentCode: "BASIC",
      componentName: "Basic Salary",
      type: "EARNING",
      unproratedAmount: unproratedBasic,
      amount: proratedBasic,
      dependsOnPaymentDays: true,
      isTaxApplicable: true,
      isStatutory: false,
      notes: `Pro-rated ${paymentDays}/${workingDays} days — ${prorationNote}`,
    });

    // Process other earnings defined in structure
    for (const item of effectiveStructureItems) {
      if (item.type !== "EARNING" || item.code === "BASIC") continue;

      let unproratedAmount = 0;
      if (item.calculation_type === "PERCENTAGE_OF_BASIC") {
        const pct = Number(item.percentage_or_amount) || 0;
        unproratedAmount = Math.round(unproratedBasic * (pct / 100));
      } else if (item.calculation_type === "PERCENTAGE_OF_CTC") {
        const pct = Number(item.percentage_or_amount) || 0;
        unproratedAmount = Math.round((ctcAnnual / 12) * (pct / 100));
      } else {
        unproratedAmount = Number(item.percentage_or_amount) || 0;
      }

      const amount = item.depends_on_payment_days !== false
        ? this.round(unproratedAmount * prorationFactor)
        : unproratedAmount;

      const noteText =
        item.calculation_type === "PERCENTAGE_OF_BASIC"
          ? `${Number(item.percentage_or_amount) || 0}% of Basic salary`
          : item.description || "";

      earningsItems.push({
        componentId: item.component_id,
        componentCode: item.code,
        componentName: item.name,
        type: "EARNING",
        unproratedAmount,
        amount,
        dependsOnPaymentDays: item.depends_on_payment_days !== false,
        isTaxApplicable: item.is_tax_applicable !== false,
        isStatutory: Boolean(item.is_statutory),
        notes: noteText,
      });
    }

    // Add Non-Taxable Approved Expense Reimbursements (Sec 10(14) compliant with receipts)
    const nonTaxReimbAmt = Math.max(0, Number(reimbursements) || 0);
    if (nonTaxReimbAmt > 0) {
      earningsItems.push({
        componentCode: "EXPENSE_REIMBURSEMENT",
        componentName: "Approved Expense Reimbursements (Non-Taxable)",
        type: "EARNING",
        unproratedAmount: nonTaxReimbAmt,
        amount: nonTaxReimbAmt,
        dependsOnPaymentDays: false,
        isTaxApplicable: false,
        isStatutory: false,
        notes: "Approved official business expenses with verified receipts (Sec 10(14) exempt)",
      });
    }

    // Add Taxable Reimbursements / Allowances (unvouchered or personal per diem)
    const taxReimbAmt = Math.max(0, Number(taxableReimbursements) || 0);
    if (taxReimbAmt > 0) {
      earningsItems.push({
        componentCode: "TAXABLE_REIMBURSEMENT",
        componentName: "Taxable Reimbursements / Perquisites",
        type: "EARNING",
        unproratedAmount: taxReimbAmt,
        amount: taxReimbAmt,
        dependsOnPaymentDays: false,
        isTaxApplicable: true,
        isStatutory: false,
        notes: "Reimbursements without supporting bills / taxable perquisites",
      });
    }

    // Add Additional Earnings if any
    for (const addEarning of additionalEarnings) {
      const amt = Number(addEarning.amount) || 0;
      if (amt > 0) {
        earningsItems.push({
          componentCode: addEarning.code || "BONUS",
          componentName: addEarning.name || "Incentive / Bonus",
          type: "EARNING",
          unproratedAmount: amt,
          amount: amt,
          dependsOnPaymentDays: false,
          isTaxApplicable: addEarning.isTaxApplicable !== false,
          isStatutory: false,
          notes: addEarning.notes || "Approved adjustment",
        });
      }
    }

    // Total Gross Pay (includes all earnings and reimbursements payable to employee)
    const grossPay = earningsItems.reduce((sum, item) => sum + item.amount, 0);

    // Taxable Gross (excludes non-taxable business expense reimbursements)
    const taxableGrossPay = earningsItems
      .filter((i) => i.isTaxApplicable !== false && i.componentCode !== "EXPENSE_REIMBURSEMENT")
      .reduce((sum, item) => sum + item.amount, 0);

    // Unprorated monthly fixed taxable gross (used to test statutory ₹21k ESIC coverage threshold)
    const unproratedTaxableGross = earningsItems
      .filter((i) => i.isTaxApplicable !== false && i.componentCode !== "EXPENSE_REIMBURSEMENT")
      .reduce((sum, item) => sum + (Number(item.unproratedAmount) || 0), 0);

    // Statutory Wage for ESIC & PT excludes non-taxable business reimbursements
    const statutoryGrossPay = taxableGrossPay;

    // 2. Calculate Deductions (Statutory & Voluntary)
    // EPF Employee Contribution (supporting ₹15k, ₹25k, or Actual ceiling, post-2014 joiner EPS rules, and VPF)
    const pfCeilingMode =
      assignment?.pf_ceiling_mode ||
      employee?.pf_ceiling_mode ||
      locationPolicy?.pf_ceiling_mode ||
      (employee?.opted_full_wage ? "ACTUAL" : "15000");
    const isPost2014NewMemberAboveCap = Boolean(
      assignment?.is_post_2014_joiner_above_cap ??
        employee?.is_post_2014_joiner_above_cap ??
        employee?.pf_member_joined_after_sep_2014
    );
    const epsEligibleOverride =
      assignment?.eps_eligible_override ?? employee?.eps_eligible_override ?? null;
    const explicitVpf = Number(assignment?.vpf_amount ?? employee?.vpf_amount) || 0;
    const vpfPercent = Number(assignment?.vpf_percent ?? employee?.vpf_percent) || 0;
    const vpfAmount = explicitVpf > 0 ? explicitVpf : Math.round(proratedBasic * (vpfPercent / 100));

    const epfBreakdown = statutoryRulesService.calculateEPF({
      basicPay: proratedBasic,
      unproratedBasicPay: unproratedBasic,
      pfCeilingMode,
      isPost2014NewMemberAboveCap,
      epsEligibleOverride,
      vpfAmount,
    });
    if (epfBreakdown.complianceFlag) {
      complianceAdvisories.push({ code: "EPF_CEILING_ADVISORY", message: epfBreakdown.complianceFlag });
    }
    const pfExcludedByStructure = effectiveStructureItems.some(
      (i) => i.code === "PF_EMPLOYEE" && i.is_active === false
    );
    if (!pfExcludedByStructure) {
      deductionItems.push({
        componentCode: "PF_EMPLOYEE",
        componentName: "Provident Fund (Employee)",
        type: "DEDUCTION",
        amount: epfBreakdown.employeePF,
        isStatutory: true,
        notes: `12% of PF Wage (₹${epfBreakdown.pfWage.toLocaleString("en-IN")})`,
      });
      if (epfBreakdown.vpf > 0) {
        deductionItems.push({
          componentCode: "VPF",
          componentName: "Voluntary Provident Fund",
          type: "DEDUCTION",
          amount: epfBreakdown.vpf,
          isStatutory: false,
          notes: "Employee voluntary contribution (no employer matching)",
        });
      }
    }

    // ESIC Employee Contribution (threshold evaluated on unprorated wage; deduction on earned statutory gross)
    const isCoveredInCurrentContributionPeriod = Boolean(
      assignment?.is_covered_in_contribution_period ??
        assignment?.is_covered_in_current_esic_period ??
        employee?.is_covered_in_contribution_period ??
        employee?.esic_enrolled_in_current_period
    );
    const esicBreakdown = statutoryRulesService.calculateESIC({
      grossPay: statutoryGrossPay,
      eligibilityGrossPay: unproratedTaxableGross > 0 ? unproratedTaxableGross : statutoryGrossPay,
      month: monthNum,
      isCoveredInCurrentContributionPeriod,
    });
    if (esicBreakdown.eligible && esicBreakdown.employeeESIC > 0) {
      deductionItems.push({
        componentCode: "ESIC_EMPLOYEE",
        componentName: "ESIC (Employee)",
        type: "DEDUCTION",
        amount: esicBreakdown.employeeESIC,
        isStatutory: true,
        notes: `0.75% of Gross Pay (₹${statutoryGrossPay.toLocaleString("en-IN")})`,
      });
    }

    // Professional Tax (Location policy custom/multi-state or Maharashtra default)
    const gender = employee?.gender || "Male";
    const ptState = locationPolicy?.state_code || employee?.pt_state || "MH";
    const ptCustomSlabs = locationPolicy?.pt_slabs_override_json || null;
    const ptBreakdown = Array.isArray(ptCustomSlabs) && ptCustomSlabs.length > 0
      ? statutoryRulesService.calculateCustomPT(statutoryGrossPay, ptCustomSlabs, monthNum)
      : statutoryRulesService.calculateMultiStatePT(statutoryGrossPay, ptState, gender, monthNum);
    if (ptBreakdown.ptAmount > 0) {
      deductionItems.push({
        componentCode: ptState === "MH" ? "PT_MAHARASHTRA" : `PT_${ptState}`,
        componentName: "Professional Tax",
        type: "DEDUCTION",
        amount: ptBreakdown.ptAmount,
        isStatutory: true,
        notes: `${ptBreakdown.stateCode} PT: ${ptBreakdown.slab}`,
      });
    }

    // Custom structure deductions (non-statutory deductions linked in salary structure)
    for (const item of effectiveStructureItems) {
      if (
        item.type !== "DEDUCTION" ||
        ["PF_EMPLOYEE", "VPF", "ESIC_EMPLOYEE", "PT_MAHARASHTRA", "TDS"].includes(item.code)
      ) {
        continue;
      }
      const rawAmt = item.calculation_type === "PERCENTAGE_OF_BASIC"
        ? Math.round(unproratedBasic * ((Number(item.percentage_or_amount) || 0) / 100))
        : Number(item.percentage_or_amount) || 0;
      const amt = item.depends_on_payment_days !== false ? this.round(rawAmt * prorationFactor) : rawAmt;
      if (amt > 0) {
        deductionItems.push({
          componentId: item.component_id,
          componentCode: item.code,
          componentName: item.name,
          type: "DEDUCTION",
          amount: amt,
          isStatutory: Boolean(item.is_statutory),
          notes: item.description || "Structure deduction",
        });
      }
    }

    // Income Tax TDS (Section 192)
    // Annual taxable projection based strictly on employee taxable earnings (excludes employer PF/gratuity CTC)
    const annualEstimatedGross = taxableGrossPay * 12;
    const regime = employee?.tax_regime || locationPolicy?.default_tax_regime || "New";
    const assessmentYear =
      employee?.assessment_year ||
      assignment?.assessment_year ||
      locationPolicy?.default_assessment_year ||
      "AY_2026_27";
    const hasYtdTracker =
      employee?.ytd_tax_deducted !== undefined && employee?.ytd_tax_deducted !== null;
    const ytdDeducted = hasYtdTracker ? Number(employee.ytd_tax_deducted) || 0 : 0;
    const fyMonthIndex = monthNum >= 4 ? monthNum - 4 : monthNum + 8;
    const remainingMonths = hasYtdTracker ? Math.max(1, 12 - fyMonthIndex) : 12;

    const tdsBreakdown = statutoryRulesService.calculateTDS({
      grossAnnual: annualEstimatedGross,
      regime,
      assessmentYear,
      ytdDeducted,
      remainingMonths,
    });
    if (tdsBreakdown.monthlyTDS > 0) {
      deductionItems.push({
        componentCode: "TDS",
        componentName: "Income Tax TDS",
        type: "DEDUCTION",
        amount: tdsBreakdown.monthlyTDS,
        isStatutory: true,
        notes: `Sec 192 TDS (${tdsBreakdown.assessmentYear}, Annual taxable ₹${tdsBreakdown.taxableIncome.toLocaleString("en-IN")})`,
      });
    }

    if (tdsBreakdown.monthlyTDS > 0 && !employee?.pan_number) {
      complianceAdvisories.push({
        code: "MISSING_PAN_SEC_206AA",
        message: "PAN missing on taxable salary slip — verify Section 206AA (20% minimum withholding) compliance.",
      });
    }
    if (!employee?.bank_account_no || !employee?.ifsc_code) {
      complianceAdvisories.push({
        code: "MISSING_BANK_DETAILS",
        message: "Bank account number or IFSC missing; NEFT payout requires bank details.",
      });
    }

    // Add Additional Custom Deductions if any
    for (const addDed of additionalDeductions) {
      const amt = Number(addDed.amount) || 0;
      if (amt > 0) {
        deductionItems.push({
          componentCode: addDed.code || "OTHER_DEDUCTION",
          componentName: addDed.name || "Authorized Recovery",
          type: "DEDUCTION",
          amount: amt,
          isStatutory: false,
          notes: addDed.notes || "Authorized adjustment",
        });
      }
    }

    const totalDeductions = deductionItems.reduce((sum, item) => sum + item.amount, 0);

    // 3. Calculate Employer Contributions
    // Employer EPF
    employerContributionItems.push({
      componentCode: "PF_EMPLOYER",
      componentName: "Provident Fund (Employer)",
      type: "EMPLOYER_CONTRIBUTION",
      amount: epfBreakdown.totalEmployerPF,
      isStatutory: true,
      notes: `EPS: ₹${epfBreakdown.employerEPS}, EPF: ₹${epfBreakdown.employerEPF}, EDLI & Admin: ₹${epfBreakdown.employerEDLI + epfBreakdown.employerAdmin}`,
    });

    // Employer ESIC
    if (esicBreakdown.eligible) {
      employerContributionItems.push({
        componentCode: "ESIC_EMPLOYER",
        componentName: "ESIC (Employer)",
        type: "EMPLOYER_CONTRIBUTION",
        amount: esicBreakdown.employerESIC,
        isStatutory: true,
        notes: `3.25% of Gross Pay`,
      });
    }

    const totalEmployerContributions = employerContributionItems.reduce((sum, item) => sum + item.amount, 0);

    // 4. Net Salary Calculation
    const rawNetPay = grossPay - totalDeductions;
    const netPay = Math.max(0, rawNetPay);
    const roundedNetPay = this.round(netPay);
    const netPayInWords = this.numberToIndianWords(roundedNetPay);
    if (rawNetPay < 0) {
      complianceAdvisories.push({
        code: "DEDUCTIONS_EXCEED_GROSS",
        message: `Total deductions (₹${totalDeductions}) exceed gross pay (₹${grossPay}); net pay floored at ₹0.`,
      });
    }
    // DB chk_salary_slips_zero_variance enforces reconciliation_variance = 0.00
    const reconciliationVariance = rawNetPay >= 0
      ? this.toDecimal2(grossPay - totalDeductions - netPay)
      : 0;

    if (
      assignment?.target_net_monthly > 0 &&
      prorationFactor === 1 &&
      nonTaxReimbAmt === 0 &&
      taxReimbAmt === 0 &&
      Math.abs(roundedNetPay - Number(assignment.target_net_monthly)) > 5
    ) {
      complianceAdvisories.push({
        code: "TARGET_NET_VARIANCE",
        message: `Calculated net ₹${roundedNetPay} differs from target net ₹${assignment.target_net_monthly} (recheck structure items vs Mode A policy).`,
      });
    }

    return {
      employeeId: employee.employee_id,
      employeeCode: employee.employee_code,
      employeeName: `${employee.first_name} ${employee.last_name}`.trim(),
      month: monthNum,
      year: yearNum,
      totalWorkingDays: workingDays,
      paymentDays,
      lwpDays: lwp,
      timesheetHours: Number(timesheetHours) || 0,
      timesheetDays: Number(timesheetDays) || 0,
      prorationBasis: effectiveBasis,
      prorationNote,
      taxableGrossPay,
      grossPay,
      totalDeductions,
      employerContributions: totalEmployerContributions,
      netPay,
      roundedNetPay,
      netPayInWords,
      reconciliationVariance,
      policySnapshot: locationPolicy ? { ...locationPolicy } : null,
      complianceAdvisories,
      earnings: earningsItems,
      deductions: deductionItems,
      employerBreakdown: employerContributionItems,
      statutoryDetails: {
        epf: epfBreakdown,
        esic: esicBreakdown,
        pt: ptBreakdown,
        tds: tdsBreakdown,
      },
    };
  }
}

export default new PayrollCalculationEngine();
