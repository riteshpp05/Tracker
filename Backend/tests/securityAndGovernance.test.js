// Backend/tests/securityAndGovernance.test.js
// Verifies strict auth fail-closed config, Maker-Checker governance across Admin/HR,
// workflow state guards, IDOR/publish checks, and controller error propagation.
import assert from "node:assert/strict";
import jwt from "jsonwebtoken";
import pool, { isDbCoolingDown, isTransientDbError } from "../src/config/database.js";
import { getJwtSecrets, isDemoMode } from "../src/config/auth.js";
import payrollController from "../src/controllers/payrollController.js";
import * as authController from "../src/controllers/authController.js";
import * as leaveController from "../src/controllers/leaveController.js";
import * as expenseController from "../src/controllers/expenseController.js";
import { deleteProjectManagerAssignment } from "../src/controllers/adminProjectAssignmentController.js";

let passed = 0;
let failed = 0;

async function asyncTest(label, fn) {
  try {
    await fn();
    console.log(`  ✓ ${label}`);
    passed++;
  } catch (err) {
    console.error(`  ✗ ${label}`);
    console.error(`    ${err.stack || err.message}`);
    failed++;
  }
}

function mockRes() {
  const headers = {};
  return {
    statusCode: 200,
    headers,
    data: null,
    body: null,
    status(code) {
      this.statusCode = code;
      return this;
    },
    setHeader(k, v) {
      headers[k] = v;
    },
    json(payload) {
      this.data = payload;
      return this;
    },
    send(payload) {
      this.body = payload;
      return this;
    },
  };
}

function withStubbedPool(queryFn, connectFn, run) {
  const origQuery = pool.query.bind(pool);
  const origConnect = pool.connect.bind(pool);
  pool.query = queryFn;
  if (connectFn) pool.connect = connectFn;
  return Promise.resolve()
    .then(run)
    .finally(() => {
      pool.query = origQuery;
      pool.connect = origConnect;
    });
}

console.log("\n🧪 Security, Fail-Closed Auth & Maker-Checker Governance Test Suite\n");

// 1. Fail-closed JWT & Demo gating
await asyncTest("Auth Config: Production without DEMO_MODE rejects missing/identical JWT secrets", async () => {
  const prevEnv = process.env.NODE_ENV;
  const prevDemo = process.env.DEMO_MODE;
  const prevSec = process.env.JWT_SECRET;
  const prevRef = process.env.JWT_REFRESH_SECRET;
  try {
    process.env.NODE_ENV = "production";
    process.env.DEMO_MODE = "false";
    delete process.env.JWT_SECRET;
    delete process.env.JWT_REFRESH_SECRET;
    assert.strictEqual(isDemoMode(), false);
    assert.throws(() => getJwtSecrets(), /JWT_SECRET/);

    process.env.JWT_SECRET = "same_secret_value_long_enough_12345";
    process.env.JWT_REFRESH_SECRET = "same_secret_value_long_enough_12345";
    assert.throws(() => getJwtSecrets(), /distinct/i);

    process.env.JWT_REFRESH_SECRET = "distinct_refresh_secret_long_67890";
    const resolved = getJwtSecrets();
    assert.strictEqual(resolved.jwtSecret, process.env.JWT_SECRET);
    assert.strictEqual(resolved.jwtRefreshSecret, process.env.JWT_REFRESH_SECRET);

    // Offline Demo Mode fast-cooldown + AggregateError handling
    process.env.DEMO_MODE = "true";
    assert.strictEqual(isDbCoolingDown(), true, "DEMO_MODE without DB config must short-circuit DB timeout");
    assert.strictEqual(
      isTransientDbError({ errors: [{ code: "ECONNREFUSED" }], message: "" }),
      true,
      "Nested AggregateError connection failures must be detected as transient"
    );
  } finally {
    process.env.NODE_ENV = prevEnv;
    process.env.DEMO_MODE = prevDemo;
    process.env.JWT_SECRET = prevSec;
    process.env.JWT_REFRESH_SECRET = prevRef;
  }
});

// 2. Refresh token must reject unsigned forged jwt.decode payloads
await asyncTest("Auth Controller: Rejects forged unsigned refresh tokens (no jwt.decode fallback)", async () => {
  const prevDemo = process.env.DEMO_MODE;
  process.env.DEMO_MODE = "false";
  try {
    const forgedToken = `${Buffer.from('{"alg":"none"}').toString("base64url")}.${Buffer.from('{"id":"e0000000-0000-0000-0000-000000000001"}').toString("base64url")}.`;
    const res = mockRes();
    await authController.refreshToken({ body: { refreshToken: forgedToken } }, res);
    assert.strictEqual(res.statusCode, 403, "Forged unsigned refresh token must return 403");
  } finally {
    process.env.DEMO_MODE = prevDemo;
  }
});

// 3. Strict 2-person Maker-Checker even for ADMIN on live controller
await asyncTest("Payroll Governance: approvePayrollRun blocks ADMIN self-approval (403) inside transaction", async () => {
  const prevDemo = process.env.DEMO_MODE;
  process.env.DEMO_MODE = "false";
  const queries = [];
  const fakeClient = {
    async query(sql) {
      queries.push(sql);
      if (sql.includes("SELECT * FROM payroll_runs")) {
        return {
          rows: [{ id: "11111111-1111-4111-8111-111111111111", status: "SUBMITTED", submitted_by: "e0000000-0000-0000-0000-000000000001" }],
        };
      }
      return { rows: [] };
    },
    release() {},
  };

  try {
    await withStubbedPool(
      () => { throw new Error("unexpected pool.query"); },
      async () => fakeClient,
      async () => {
        const res = mockRes();
        await payrollController.approvePayrollRun(
          {
            params: { id: "11111111-1111-4111-8111-111111111111" },
            body: { approvalNotes: "Self attempt" },
            user: { id: "e0000000-0000-0000-0000-000000000001", role: "ADMIN" },
          },
          res
        );
        assert.strictEqual(res.statusCode, 403, "Self-approval must fail with 403 even for ADMIN");
        assert.ok(queries.some((q) => q === "ROLLBACK"), "Must rollback transaction on violation");
      }
    );
  } finally {
    process.env.DEMO_MODE = prevDemo;
  }
});

// 4. RejectPayrollRun writes rejection_reason
await asyncTest("Payroll Governance: rejectPayrollRun persists rejection_reason and requires distinct checker", async () => {
  const prevDemo = process.env.DEMO_MODE;
  process.env.DEMO_MODE = "false";
  let updateSql = "";
  const fakeClient = {
    async query(sql) {
      if (sql.includes("SELECT * FROM payroll_runs")) {
        return {
          rows: [{ id: "11111111-1111-4111-8111-111111111111", status: "SUBMITTED", submitted_by: "e0000000-0000-0000-0000-000000000002" }],
        };
      }
      if (sql.includes("UPDATE payroll_runs SET")) updateSql = sql;
      return { rows: [] };
    },
    release() {},
  };

  try {
    await withStubbedPool(
      () => ({ rows: [] }),
      async () => fakeClient,
      async () => {
        const res = mockRes();
        await payrollController.rejectPayrollRun(
          {
            params: { id: "11111111-1111-4111-8111-111111111111" },
            body: { rejectionReason: "Incorrect LOP days" },
            user: { id: "e0000000-0000-0000-0000-000000000001", role: "ADMIN", email: "admin@test.com" },
          },
          res
        );
        assert.strictEqual(res.statusCode, 200);
        assert.ok(updateSql.includes("rejection_reason ="), "Must persist rejection_reason column");
      }
    );
  } finally {
    process.env.DEMO_MODE = prevDemo;
  }
});

// 5. Bank export & recordPayment require FINALIZED status
await asyncTest("Payroll Governance: recordPayment and exportBankPaymentFile reject non-finalized runs", async () => {
  const prevDemo = process.env.DEMO_MODE;
  process.env.DEMO_MODE = "false";
  const fakeClient = {
    async query(sql) {
      if (sql.includes("SELECT * FROM payroll_runs")) {
        return { rows: [{ id: "11111111-1111-4111-8111-111111111111", status: "APPROVED" }] };
      }
      return { rows: [] };
    },
    release() {},
  };

  try {
    await withStubbedPool(
      async () => ({ rows: [{ id: "11111111-1111-4111-8111-111111111111", status: "APPROVED" }] }),
      async () => fakeClient,
      async () => {
        const payRes = mockRes();
        await payrollController.recordPayment(
          { params: { id: "11111111-1111-4111-8111-111111111111" }, body: {}, user: { id: "u1" } },
          payRes
        );
        assert.strictEqual(payRes.statusCode, 400, "Cannot record payment before FINALIZED");

        const bankRes = mockRes();
        await payrollController.exportBankPaymentFile(
          { params: { id: "11111111-1111-4111-8111-111111111111" }, user: { id: "u1" } },
          bankRes
        );
        assert.strictEqual(bankRes.statusCode, 400, "Cannot export NEFT CSV before FINALIZED");
      }
    );
  } finally {
    process.env.DEMO_MODE = prevDemo;
  }
});

// 6. Employees cannot read DRAFT slips or other employees' slips
await asyncTest("Payslip Isolation: EMPLOYEE blocked from DRAFT slip (403) and other employee slip (403)", async () => {
  const prevDemo = process.env.DEMO_MODE;
  process.env.DEMO_MODE = "false";
  try {
    await withStubbedPool(
      async () => ({
        rows: [{
          id: "slip-1",
          employee_id: "emp-a",
          run_status: "DRAFT",
          bank_account_no: "123456789012",
        }],
      }),
      null,
      async () => {
        const draftRes = mockRes();
        await payrollController.getSalarySlip(
          { params: { id: "slip-1" }, user: { id: "emp-a", role: "EMPLOYEE" } },
          draftRes
        );
        assert.strictEqual(draftRes.statusCode, 403, "EMPLOYEE must not read DRAFT slips");

        const otherRes = mockRes();
        await payrollController.getSalarySlip(
          { params: { id: "slip-1" }, user: { id: "emp-b", role: "EMPLOYEE" } },
          otherRes
        );
        assert.strictEqual(otherRes.statusCode, 403, "EMPLOYEE must not read another employee's slip");
      }
    );
  } finally {
    process.env.DEMO_MODE = prevDemo;
  }
});

// 7. calculateCtcBreakup populates gratuity from GRATUITY_PROVISION & DB errors fail closed when !DEMO_MODE
await asyncTest("CTC Breakup & Fail-Closed DB: gratuity > 0 & getPayrollRuns returns 500 when !DEMO_MODE", async () => {
  const prevDemo = process.env.DEMO_MODE;
  process.env.DEMO_MODE = "false";
  try {
    const ctcRes = mockRes();
    await payrollController.calculateCtcBreakup(
      { body: { annualCtc: 1200000, basicPercent: 50, pfCeilingMode: "15000", hraType: "METRO" } },
      ctcRes
    );
    assert.strictEqual(ctcRes.statusCode, 200);
    assert.ok(ctcRes.data.data.employerContributions.gratuity > 0, "Gratuity must be extracted cleanly");

    await withStubbedPool(
      async () => { throw new Error("connection terminated"); },
      null,
      async () => {
        const runsRes = mockRes();
        await payrollController.getPayrollRuns({}, runsRes);
        assert.strictEqual(runsRes.statusCode, 500, "DB error outside DEMO_MODE must fail with 500, not mock data");
      }
    );
  } finally {
    process.env.DEMO_MODE = prevDemo;
  }
});

// 8. Leave/Expense self-approval guard & UUID-pair parsing
await asyncTest("HR Self-Approval & UUID Parsing Guards", async () => {
  const fakeLeaveClient = {
    async query(sql) {
      if (sql.includes("SELECT * FROM leave_requests")) {
        return { rows: [{ id: "l1", employee_id: "mgr-1", status: "Pending" }] };
      }
      return { rows: [] };
    },
    release() {},
  };

  await withStubbedPool(
    async () => ({ rows: [{ id: "e1", employee_id: "mgr-1", status: "Pending", module_manager_id: "mgr-1", department: 2 }] }),
    async () => fakeLeaveClient,
    async () => {
      const leaveRes = mockRes();
      await leaveController.approveLeave(
        { params: { id: "l1" }, body: {}, user: { id: "mgr-1", role: "MANAGER", departmentId: 2 } },
        leaveRes
      );
      assert.strictEqual(leaveRes.statusCode, 403, "Manager cannot approve own leave");

      const expRes = mockRes();
      await expenseController.approveExpenseClaim(
        { params: { id: "e1" }, body: {}, user: { id: "mgr-1", role: "MANAGER", departmentId: 2 } },
        expRes
      );
      assert.strictEqual(expRes.statusCode, 403, "Manager cannot approve own expense");
    }
  );

  // Admin project-manager deletion UUID pair validation
  const badRes = mockRes();
  await deleteProjectManagerAssignment({ params: { assignmentId: "not-valid-pair" } }, badRes);
  assert.strictEqual(badRes.statusCode, 400);

  let deletedParams = null;
  await withStubbedPool(
    () => ({ rows: [] }),
    async () => ({
      async query(sql, params) {
        if (sql.includes("DELETE FROM ticket_manager_scope")) {
          deletedParams = params;
          return { rows: [{ id: "s1" }] };
        }
        return { rows: [] };
      },
      release() {},
    }),
    async () => {
      const u1 = "b1000000-0000-0000-0000-000000000001";
      const u2 = "e0000000-0000-0000-0000-000000000003";
      const okRes = mockRes();
      await deleteProjectManagerAssignment({ params: { assignmentId: `${u1}-${u2}` } }, okRes);
      assert.strictEqual(okRes.statusCode, 200);
      assert.deepStrictEqual(deletedParams, [u1, u2], "Full 36-char UUID pair must be extracted intact");
    }
  );
});

console.log(`\n${"═".repeat(60)}`);
console.log(`Security & Governance Results: ${passed} passed, ${failed} failed`);
if (failed > 0) {
  process.exit(1);
}
process.exit(0);
