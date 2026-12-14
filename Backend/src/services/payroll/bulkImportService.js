/**
 * bulkImportService.js
 * ─────────────────────────────────────────────────────────────────────────────
 * Bulk employee import from CSV or XLSX for the Location Policy payroll engine.
 *
 * Supports 300+ employees in a single batch.
 * Uses ExcelJS for XLSX parsing (already in Backend/package.json).
 * CSV is parsed with Node.js built-ins (no extra dependency).
 *
 * Template columns (header row must match exactly, case-insensitive):
 *   employee_code, first_name, last_name, location_code,
 *   designation, department, joining_date,
 *   target_net_salary, target_annual_ctc,
 *   bank_name, bank_account, ifsc,
 *   pan, uan, gender, date_of_birth, personal_email
 *
 * All columns except employee_code, first_name, last_name are optional.
 * ─────────────────────────────────────────────────────────────────────────────
 */

import ExcelJS   from "exceljs";
import bcrypt    from "bcryptjs";
import crypto    from "crypto";
import db        from "../../config/database.js";
import { getPolicyByCode, listPolicies } from "./locationPolicyService.js";
import payrollValidationService from "./payrollValidationService.js";
import ctcReconciliationEngine  from "./ctcReconciliationEngine.js";
import bankExportService        from "./bankPaymentExportService.js";

// ─── Constants ────────────────────────────────────────────────────────────────

const TEMPLATE_HEADERS = [
  "employee_code",
  "first_name",
  "last_name",
  "location_code",
  "designation",
  "department",
  "joining_date",
  "target_net_salary",
  "target_annual_ctc",
  "bank_name",
  "bank_account",
  "ifsc",
  "pan",
  "uan",
  "gender",
  "date_of_birth",
  "personal_email",
];

const REQUIRED_COLUMNS = ["employee_code", "first_name", "last_name"];

// ─── CSV Parsing ──────────────────────────────────────────────────────────────

function parseCsvLine(line) {
  const cells = [];
  let current = "";
  let inQuotes = false;

  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (ch === '"') {
      if (inQuotes && line[i + 1] === '"') {
        current += '"';
        i++;
      } else {
        inQuotes = !inQuotes;
      }
    } else if (ch === "," && !inQuotes) {
      cells.push(current.trim());
      current = "";
    } else {
      current += ch;
    }
  }
  cells.push(current.trim());
  return cells;
}

function normalizeHeaderName(raw) {
  return String(raw || "")
    .replace(/^\uFEFF/, "")
    .trim()
    .toLowerCase()
    .replace(/\s+/g, "_")
    .replace(/[^a-z0-9_]/g, "");
}

function extractCellText(cell) {
  if (cell === undefined || cell === null) return "";
  if (cell instanceof Date && !Number.isNaN(cell.getTime())) {
    const y = cell.getFullYear();
    const m = String(cell.getMonth() + 1).padStart(2, "0");
    const d = String(cell.getDate()).padStart(2, "0");
    return `${y}-${m}-${d}`;
  }
  if (typeof cell === "object") {
    if (Array.isArray(cell.richText)) {
      return cell.richText.map((part) => part.text || "").join("").trim();
    }
    if (cell.result !== undefined && cell.result !== null) {
      return extractCellText(cell.result);
    }
    if (typeof cell.text === "string") {
      return cell.text.trim();
    }
    if (typeof cell.hyperlink === "string") {
      return cell.hyperlink.trim();
    }
  }
  return String(cell).trim();
}

/**
 * Parse a CSV buffer into an array of row objects keyed by normalised header names.
 * Supports RFC-4180 quoted commas/quotes and skips blank or `#` comment lines.
 * @param {Buffer} buffer
 * @returns {{ headers: string[], rows: object[] }}
 */
function parseCsv(buffer) {
  const text = buffer
    .toString("utf-8")
    .replace(/^\uFEFF/, "")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n");
  const lines = text
    .split("\n")
    .filter((l) => l.trim().length > 0 && !l.trim().startsWith("#"));

  if (lines.length < 2) {
    throw Object.assign(new Error("CSV file must contain a header row and at least one data row"), { statusCode: 400 });
  }

  const headers = parseCsvLine(lines[0]).map(normalizeHeaderName);
  const rows    = [];

  for (let i = 1; i < lines.length; i++) {
    const cells = parseCsvLine(lines[i]);
    const row   = {};
    headers.forEach((h, idx) => {
      if (!h) return;
      row[h] = (cells[idx] || "").trim();
    });
    if (Object.values(row).every((v) => v === "")) continue;
    rows.push(row);
  }

  return { headers, rows };
}

// ─── XLSX Parsing ─────────────────────────────────────────────────────────────

/**
 * Parse an XLSX buffer (Sheet 1) into an array of row objects.
 * @param {Buffer} buffer
 * @returns {Promise<{ headers: string[], rows: object[] }>}
 */
async function parseXlsx(buffer) {
  const workbook = new ExcelJS.Workbook();
  await workbook.xlsx.load(buffer);
  const sheet   = workbook.worksheets[0];

  if (!sheet) {
    throw Object.assign(new Error("XLSX file contains no sheets"), { statusCode: 400 });
  }

  const allRows  = [];
  sheet.eachRow({ includeEmpty: false }, (row) => {
    allRows.push(row.values.slice(1)); // ExcelJS row.values[0] is undefined
  });

  if (allRows.length < 2) {
    throw Object.assign(new Error("XLSX file must contain a header row and at least one data row"), { statusCode: 400 });
  }

  const headers = allRows[0].map((h) => normalizeHeaderName(extractCellText(h)));
  const rows    = [];

  for (let i = 1; i < allRows.length; i++) {
    const cells = allRows[i];
    const row   = {};
    headers.forEach((h, idx) => {
      if (!h) return;
      row[h] = extractCellText(cells[idx]);
    });
    // Skip fully-empty rows
    if (Object.values(row).every(v => v === "")) continue;
    rows.push(row);
  }

  return { headers, rows };
}

// ─── Row Validation ───────────────────────────────────────────────────────────

/**
 * Validate a single parsed row.
 * Returns { valid: true, data: cleanedRow } or { valid: false, errors: [] }
 * @param {object} row     Raw parsed row
 * @param {number} rowNum  1-based row number (for error messages)
 * @returns {{ valid: boolean, errors: object[], data: object }}
 */
async function validateRow(row, rowNum, policyMap = null) {
  const errors = [];

  // ── Required fields ──────────────────────────────────────────────────
  for (const col of REQUIRED_COLUMNS) {
    if (!row[col] || String(row[col]).trim() === "") {
      errors.push({ row: rowNum, field: col, message: `${col} is required` });
    }
  }

  // ── Employee code format (alphanumeric, 2–20 chars) ──────────────────
  const code = String(row.employee_code || "").trim().toUpperCase();
  if (code && !/^[A-Z0-9_-]{2,20}$/.test(code)) {
    errors.push({ row: rowNum, field: "employee_code", message: `employee_code '${code}' must be 2-20 alphanumeric/hyphen/underscore chars` });
  }

  // ── PAN ─────────────────────────────────────────────────────────────
  if (row.pan && !payrollValidationService.isValidPAN(row.pan)) {
    errors.push({ row: rowNum, field: "pan", message: `PAN '${row.pan}' is not a valid Indian PAN format (AAAAA1234A)` });
  }

  // ── UAN ─────────────────────────────────────────────────────────────
  if (row.uan && !payrollValidationService.isValidUAN(row.uan)) {
    errors.push({ row: rowNum, field: "uan", message: `UAN '${row.uan}' must be exactly 12 numeric digits` });
  }

  // ── IFSC ─────────────────────────────────────────────────────────────
  if (row.ifsc) {
    const ifscResult = bankExportService.validateIFSC(row.ifsc);
    if (!ifscResult.valid) {
      errors.push({ row: rowNum, field: "ifsc", message: `IFSC '${row.ifsc}': ${ifscResult.error}` });
    }
  }

  // ── Bank account ──────────────────────────────────────────────────────
  if (row.bank_account) {
    const accResult = bankExportService.validateAccountNumber(row.bank_account);
    if (!accResult.valid) {
      errors.push({ row: rowNum, field: "bank_account", message: `bank_account: ${accResult.error}` });
    }
  }

  // ── Salary amounts ────────────────────────────────────────────────────
  if (row.target_net_salary && isNaN(Number(row.target_net_salary))) {
    errors.push({ row: rowNum, field: "target_net_salary", message: "target_net_salary must be a number" });
  }
  if (row.target_annual_ctc && isNaN(Number(row.target_annual_ctc))) {
    errors.push({ row: rowNum, field: "target_annual_ctc", message: "target_annual_ctc must be a number" });
  }

  // ── Joining date ──────────────────────────────────────────────────────
  let joiningDate = null;
  if (row.joining_date) {
    const d = new Date(row.joining_date);
    if (isNaN(d.getTime())) {
      errors.push({ row: rowNum, field: "joining_date", message: `joining_date '${row.joining_date}' is not a valid date (use YYYY-MM-DD)` });
    } else {
      joiningDate = d.toISOString().split("T")[0];
    }
  }

  // ── Location policy lookup ────────────────────────────────────────────
  let locationPolicyId = null;
  if (row.location_code) {
    const code = String(row.location_code).trim().toUpperCase();
    const policy = policyMap ? policyMap.get(code) : await getPolicyByCode(code);
    if (!policy) {
      errors.push({ row: rowNum, field: "location_code", message: `location_code '${row.location_code}' does not match any active location policy` });
    } else {
      locationPolicyId = policy.id;
    }
  }

  // ── Gender ────────────────────────────────────────────────────────────
  const gender = String(row.gender || "Male").trim();
  if (gender && !["male", "female", "other"].includes(gender.toLowerCase())) {
    errors.push({ row: rowNum, field: "gender", message: `gender '${gender}' must be Male, Female, or Other` });
  }

  if (errors.length > 0) {
    return { valid: false, errors, data: null };
  }

  return {
    valid: true,
    errors: [],
    data: {
      employee_code:      code,
      first_name:         String(row.first_name || "").trim(),
      last_name:          String(row.last_name  || "").trim(),
      location_policy_id: locationPolicyId,
      designation:        String(row.designation  || "").trim() || null,
      department:         String(row.department   || "").trim() || null,
      joining_date:       joiningDate,
      target_net_salary:  row.target_net_salary  ? Number(row.target_net_salary)  : null,
      target_annual_ctc:  row.target_annual_ctc  ? Number(row.target_annual_ctc)  : null,
      bank_name:          String(row.bank_name    || "").trim() || null,
      bank_account_no:    String(row.bank_account || "").trim() || null,
      ifsc_code:          row.ifsc ? String(row.ifsc).trim().toUpperCase() : null,
      pan_number:         row.pan  ? String(row.pan).trim().toUpperCase()  : null,
      uan_number:         row.uan  ? String(row.uan).trim()                : null,
      gender:             gender,
      date_of_birth:      row.date_of_birth  || null,
      personal_email:     row.personal_email || null,
    },
  };
}

// ─── Public API ───────────────────────────────────────────────────────────────

/**
 * Parse a CSV or XLSX buffer and return headers + raw rows.
 * Detects format from XLSX magic bytes; falls back to CSV.
 * @param {Buffer} fileBuffer
 * @returns {Promise<{ headers: string[], rows: object[] }>}
 */
export async function parseBulkTemplate(fileBuffer) {
  // XLSX magic bytes: PK\x03\x04
  const isXlsx = fileBuffer[0] === 0x50 && fileBuffer[1] === 0x4B;
  return isXlsx ? parseXlsx(fileBuffer) : parseCsv(fileBuffer);
}

/**
 * Validate all parsed rows.
 * @param {object[]} rows  Raw rows from parseBulkTemplate
 * @returns {Promise<{ valid: object[], errors: { row, field, message }[] }>}
 */
export async function validateBulkRows(rows) {
  const valid  = [];
  const errors = [];

  // Pre-fetch all policies once into a map for fast in-memory validation
  let policyMap = new Map();
  try {
    const allPolicies = await listPolicies({ includeInactive: false });
    policyMap = new Map(allPolicies.map((p) => [String(p.code).toUpperCase(), p]));
  } catch (err) {
    console.warn("Could not pre-fetch location policies for bulk validation:", err.message);
  }

  for (let i = 0; i < rows.length; i++) {
    const result = await validateRow(rows[i], i + 2, policyMap); // +2: 1-based + skip header
    if (result.valid) {
      valid.push(result.data);
    } else {
      errors.push(...result.errors);
    }
  }

  return { valid, errors };
}

/**
 * Bulk-import validated employee rows into the payroll_import_staging table.
 *
 * WHY STAGING?
 * The `employees` table requires email (UNIQUE NOT NULL), password_hash (NOT NULL),
 * and role (FK NOT NULL) for authentication. Bulk payroll imports typically arrive
 * without these auth credentials. The staging table holds payroll data; HR then
 * promotes each record to a full account by assigning credentials and role.
 *
 * Deduplicates by employee_code within the same import (first occurrence wins).
 * Records already in staging with import_status='PROMOTED' are also skipped.
 *
 * @param {object[]} validRows  Already-validated clean rows
 * @param {string}   createdBy  Actor UUID
 * @returns {Promise<{ imported: number, skipped: number, skippedCodes: string[], errors: object[] }>}
 */
export async function importValidRows(validRows, createdBy) {
  if (!Array.isArray(validRows) || validRows.length === 0) {
    return { imported: 0, skipped: 0, skippedCodes: [], errors: [] };
  }

  // ── Check for already-promoted codes ──────────────────────────────────
  const codes    = validRows.map(r => r.employee_code);
  const existing = await db.query(
    `SELECT employee_code FROM payroll_import_staging
     WHERE employee_code = ANY($1) AND import_status = 'PROMOTED'`,
    [codes]
  );
  const promotedSet = new Set(existing.rows.map(r => r.employee_code));

  // De-duplicate within this import batch (first occurrence wins)
  const seen     = new Set();
  const toInsert = [];
  const skipped  = [];

  for (const r of validRows) {
    if (promotedSet.has(r.employee_code) || seen.has(r.employee_code)) {
      skipped.push(r.employee_code);
    } else {
      seen.add(r.employee_code);
      toInsert.push(r);
    }
  }

  if (toInsert.length === 0) {
    return { imported: 0, skipped: skipped.length, skippedCodes: skipped, errors: [] };
  }

  // ── Typed Batch INSERT into staging using UNNEST arrays ────────────────
  const insertErrors = [];
  let importedCount  = 0;

  const BATCH_SIZE = 50;
  for (let start = 0; start < toInsert.length; start += BATCH_SIZE) {
    const batch = toInsert.slice(start, start + BATCH_SIZE);

    try {
      const result = await db.query(
        `INSERT INTO payroll_import_staging (
           employee_code, first_name, last_name,
           designation, department, gender,
           date_of_birth, joining_date, personal_email,
           pan_number, uan_number,
           bank_name, bank_account_no, ifsc_code,
           location_policy_id,
           target_net_salary, target_annual_ctc,
           imported_by
         )
         SELECT
           u.employee_code, u.first_name, u.last_name,
           u.designation, u.department, u.gender,
           u.date_of_birth, u.joining_date, u.personal_email,
           u.pan_number, u.uan_number,
           u.bank_name, u.bank_account_no, u.ifsc_code,
           u.location_policy_id,
           u.target_net_salary, u.target_annual_ctc,
           $18::uuid
         FROM UNNEST(
           $1::varchar[], $2::varchar[], $3::varchar[],
           $4::varchar[], $5::varchar[], $6::varchar[],
           $7::date[],    $8::date[],    $9::varchar[],
           $10::varchar[], $11::varchar[],
           $12::varchar[], $13::varchar[], $14::varchar[],
           $15::uuid[],
           $16::numeric[], $17::numeric[]
         ) AS u(
           employee_code, first_name, last_name,
           designation, department, gender,
           date_of_birth, joining_date, personal_email,
           pan_number, uan_number,
           bank_name, bank_account_no, ifsc_code,
           location_policy_id,
           target_net_salary, target_annual_ctc
         )
         RETURNING employee_code`,
        [
          batch.map((r) => r.employee_code),
          batch.map((r) => r.first_name),
          batch.map((r) => r.last_name),
          batch.map((r) => r.designation || null),
          batch.map((r) => r.department || null),
          batch.map((r) => r.gender || "Male"),
          batch.map((r) => r.date_of_birth || null),
          batch.map((r) => r.joining_date || null),
          batch.map((r) => r.personal_email || null),
          batch.map((r) => r.pan_number || null),
          batch.map((r) => r.uan_number || null),
          batch.map((r) => r.bank_name || null),
          batch.map((r) => r.bank_account_no || null),
          batch.map((r) => r.ifsc_code || null),
          batch.map((r) => r.location_policy_id || null),
          batch.map((r) => (r.target_net_salary != null ? Number(r.target_net_salary) : null)),
          batch.map((r) => (r.target_annual_ctc != null ? Number(r.target_annual_ctc) : null)),
          createdBy || null,
        ]
      );
      importedCount += result.rowCount;
    } catch (batchErr) {
      insertErrors.push({
        batch:   `rows ${start + 1}–${start + batch.length}`,
        message: batchErr.message,
      });
    }
  }

  return {
    imported:     importedCount,
    skipped:      skipped.length,
    skippedCodes: skipped,
    errors:       insertErrors,
    note:         "Records imported to payroll_import_staging. HR can promote them to active employee accounts via POST /api/payroll/bulk-import/promote.",
  };
}

/**
 * Promote PENDING (or FAILED retry) staged import rows into `employees`,
 * `employee_statutory_profiles`, and initial `employee_salary_assignments`.
 *
 * Uses savepoints inside a transaction so partial valid rows succeed cleanly
 * while conflicting rows record their exact reason in `promotion_error`.
 */
export async function promoteStagedRows({
  stagingIds = null,
  roleName = "EMPLOYEE",
  initialPassword = null,
  actorId = null,
} = {}) {
  const client = await db.connect();
  const summary = { promoted: 0, failed: 0, promotedIds: [], errors: [] };

  try {
    await client.query("BEGIN");

    const roleRes = await client.query(
      `SELECT id FROM user_roles WHERE UPPER(name) = UPPER($1) LIMIT 1`,
      [roleName]
    );
    const roleId = roleRes.rows[0]?.id;
    if (!roleId) {
      throw Object.assign(new Error(`Role '${roleName}' not found in user_roles`), { statusCode: 400 });
    }

    const deptRes = await client.query(`SELECT id, LOWER(name) AS lname, LOWER(COALESCE(code, '')) AS lcode FROM departments`);
    const deptByKey = new Map();
    for (const d of deptRes.rows) {
      deptByKey.set(d.lname, d.id);
      if (d.lcode) deptByKey.set(d.lcode, d.id);
    }

    const polRes = await client.query(`SELECT * FROM payroll_location_policies WHERE is_active = TRUE`);
    const policyMap = new Map(polRes.rows.map((p) => [p.id, p]));

    const structRes = await client.query(
      `SELECT id, code FROM salary_structures WHERE is_active = TRUE ORDER BY (UPPER(code) = 'STD') DESC, id ASC LIMIT 1`
    );
    const defaultStructureId = structRes.rows[0]?.id || null;

    const stagedQuery = Array.isArray(stagingIds) && stagingIds.length > 0
      ? `SELECT * FROM payroll_import_staging WHERE id = ANY($1::uuid[]) AND import_status IN ('PENDING', 'FAILED') ORDER BY imported_at ASC FOR UPDATE`
      : `SELECT * FROM payroll_import_staging WHERE import_status = 'PENDING' ORDER BY imported_at ASC FOR UPDATE`;
    const stagedParams = Array.isArray(stagingIds) && stagingIds.length > 0 ? [stagingIds] : [];
    const stagedRes = await client.query(stagedQuery, stagedParams);

    for (const row of stagedRes.rows) {
      const spName = `sp_promote_${row.id.replace(/-/g, "")}`;
      await client.query(`SAVEPOINT ${spName}`);
      try {
        const email = (row.personal_email || `${row.employee_code.toLowerCase()}@shendeindustries.com`).trim().toLowerCase();
        const rawPassword = initialPassword || crypto.randomBytes(12).toString("base64url");
        const passwordHash = await bcrypt.hash(rawPassword, 10);

        const deptKey = String(row.department || "").trim().toLowerCase();
        let departmentId = deptKey ? deptByKey.get(deptKey) || null : null;
        if (deptKey && !departmentId) {
          const insDept = await client.query(
            `INSERT INTO departments (name) VALUES ($1) ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id`,
            [row.department.trim()]
          );
          departmentId = insDept.rows[0].id;
          deptByKey.set(deptKey, departmentId);
        }

        const pol = row.location_policy_id ? policyMap.get(row.location_policy_id) || null : null;
        const targetNet = row.target_net_salary != null ? Number(row.target_net_salary) : null;
        const targetCtc = row.target_annual_ctc != null ? Number(row.target_annual_ctc) : null;
        const calcMode = targetNet > 0 ? "MODE_A_NET_TO_CTC" : "MODE_B_CTC_TO_NET";

        const empIns = await client.query(
          `INSERT INTO employees (
             employee_code, first_name, last_name, email, password_hash, role,
             department, designation, gender, doj, pan_number, uan_number,
             bank_name, bank_account_no, ifsc_code, location_policy_id,
             calculation_mode, target_net_monthly, approved_annual_ctc, is_active
           ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,$19,TRUE)
           RETURNING employee_id`,
          [
            row.employee_code,
            row.first_name,
            row.last_name,
            email,
            passwordHash,
            roleId,
            departmentId,
            row.designation || null,
            row.gender || "Male",
            row.joining_date || new Date().toISOString().slice(0, 10),
            row.pan_number || null,
            row.uan_number || null,
            row.bank_name || null,
            row.bank_account_no || null,
            row.ifsc_code || null,
            row.location_policy_id || null,
            calcMode,
            targetNet,
            targetCtc,
          ]
        );
        const employeeId = empIns.rows[0].employee_id;

        await client.query(
          `INSERT INTO employee_statutory_profiles (employee_id, pan_number, uan_number)
           VALUES ($1, $2, $3) ON CONFLICT (employee_id) DO NOTHING`,
          [employeeId, row.pan_number || null, row.uan_number || null]
        );

        if (defaultStructureId && (targetNet > 0 || targetCtc > 0)) {
          let baseMonthly = 0;
          let annualCtc = targetCtc || 0;
          if (targetNet > 0 && pol) {
            const decomp = ctcReconciliationEngine.decomposeFromNetSalary({
              netSalary: targetNet,
              policy: pol,
              gender: row.gender || "Male",
              useGrossForPt: true,
            });
            if (decomp.isValid) {
              baseMonthly = decomp.earnings?.basic || 0;
              annualCtc = annualCtc || decomp.yearlyCtc || 0;
            }
          } else if (annualCtc > 0) {
            baseMonthly = Math.round((annualCtc / 12) * 0.4);
          }

          if (baseMonthly > 0 || annualCtc > 0) {
            await client.query(
              `INSERT INTO employee_salary_assignments (
                 employee_id, structure_id, base_monthly_salary, ctc_annual, from_date, is_active, created_by
               ) VALUES ($1, $2, $3, $4, $5, TRUE, $6)`,
              [
                employeeId,
                defaultStructureId,
                baseMonthly,
                annualCtc,
                row.joining_date || new Date().toISOString().slice(0, 10),
                actorId || null,
              ]
            );
          }
        }

        await client.query(
          `UPDATE payroll_import_staging
           SET import_status = 'PROMOTED', employee_id = $1, promoted_at = NOW(), promotion_error = NULL
           WHERE id = $2`,
          [employeeId, row.id]
        );
        await client.query(`RELEASE SAVEPOINT ${spName}`);
        summary.promoted += 1;
        summary.promotedIds.push({ stagingId: row.id, employeeId, employeeCode: row.employee_code });
      } catch (rowErr) {
        await client.query(`ROLLBACK TO SAVEPOINT ${spName}`);
        await client.query(
          `UPDATE payroll_import_staging
           SET import_status = 'FAILED', promotion_error = $1
           WHERE id = $2`,
          [rowErr.message, row.id]
        );
        summary.failed += 1;
        summary.errors.push({
          stagingId: row.id,
          employeeCode: row.employee_code,
          error: rowErr.message,
        });
      }
    }

    await client.query("COMMIT");
    return summary;
  } catch (err) {
    await client.query("ROLLBACK").catch(() => {});
    throw err;
  } finally {
    client.release();
  }
}

/**
 * Build and return a CSV template string for download.
 * @returns {string}
 */
export function getTemplateCsv() {
  const header  = TEMPLATE_HEADERS.join(",");
  const example = [
    "EMP001", "Rajesh", "Sharma", "BRANCH-ALPHA",
    "Engineer", "Engineering", "2024-01-15",
    "26000", "381132",
    "HDFC Bank", "00001234567890", "HDFC0001234",
    "AAAAA1234A", "123456789012",
    "Male", "1990-05-20", "rajesh@example.com",
  ].join(",");
  const notes = [
    "# NOTES:",
    "# employee_code: unique identifier (required)",
    "# first_name / last_name: required",
    "# location_code: must match an active Location Policy code",
    "# target_net_salary: monthly net in-hand in ₹ (for Mode A / Net-to-CTC)",
    "# target_annual_ctc: approved annual CTC in ₹ (for Mode B / CTC-to-Net)",
    "# pan: Indian PAN format AAAAA1234A",
    "# uan: 12-digit EPFO UAN",
    "# ifsc: 11-character bank IFSC code",
    "# joining_date / date_of_birth: YYYY-MM-DD format",
  ].join("\n");

  return `${header}\n${example}\n${notes}`;
}
