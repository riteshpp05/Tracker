-- =====================================================================
-- 10-PRODUCTION-HARDENING.SQL
-- Idempotent Production Schema Consolidation & Hardening
-- =====================================================================

BEGIN;

-- 1. Employee statutory & payroll profile columns required by payroll collector/engine
ALTER TABLE employees
    ADD COLUMN IF NOT EXISTS gender VARCHAR(20) DEFAULT 'Male',
    ADD COLUMN IF NOT EXISTS ytd_tax_deducted NUMERIC(12,2) DEFAULT 0,
    ADD COLUMN IF NOT EXISTS assessment_year VARCHAR(20) DEFAULT 'AY_2026_27';

-- 2. Track exactly which payroll run settled each approved expense claim
ALTER TABLE expense_claims
    ADD COLUMN IF NOT EXISTS paid_in_payroll_run_id UUID REFERENCES payroll_runs(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_exp_claims_paid_run
    ON expense_claims(paid_in_payroll_run_id)
    WHERE paid_in_payroll_run_id IS NOT NULL;

-- 3. Drop redundant BEFORE UPDATE trigger on payroll_location_policies
-- (trg_increment_policy_version in 08 already updates updated_at + version)
DROP TRIGGER IF EXISTS trg_location_policy_updated_at ON payroll_location_policies;

-- 4. Ensure unique statutory config per (statutory_code, config_version)
DO $$
BEGIN
    DELETE FROM payroll_statutory_configs a
    USING payroll_statutory_configs b
    WHERE a.id > b.id
      AND a.statutory_code = b.statutory_code
      AND a.config_version = b.config_version;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS uq_payroll_statutory_configs_code_version
    ON payroll_statutory_configs(statutory_code, config_version);

-- 5. Ensure full set of timesheet_status rows exist
SELECT setval(
    pg_get_serial_sequence('timesheet_status', 'id'),
    COALESCE((SELECT MAX(id) FROM timesheet_status), 1)
);

INSERT INTO timesheet_status (name)
VALUES
    ('Draft'),
    ('Saved'),
    ('Submitted'),
    ('Manager_Approved'),
    ('Manager_Rejected'),
    ('Partially_Approved'),
    ('Partially_Rejected'),
    ('Admin_Approved'),
    ('Admin_Rejected'),
    ('Approved'),
    ('Rejected'),
    ('Locked')
ON CONFLICT (name) DO NOTHING;

-- 6. Ensure ticket_assignments, daily_timesheet_entries & ticket_manager_scope view rules match controllers
ALTER TABLE ticket_assignments
    ADD COLUMN IF NOT EXISTS billable_hours NUMERIC(10,2) DEFAULT 0,
    ADD COLUMN IF NOT EXISTS client_id UUID REFERENCES client_master(client_id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS assign_start_date DATE,
    ADD COLUMN IF NOT EXISTS assign_end_date DATE,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP;

ALTER TABLE daily_timesheet_entries
    ADD COLUMN IF NOT EXISTS ticket_manager_assign_id UUID;

CREATE OR REPLACE VIEW ticket_manager_scope AS
SELECT
    ticket_assignments_id AS id,
    ticket_id,
    employee_id AS manager_id,
    project_id,
    client_id,
    assigned_by,
    assigned_date,
    assign_start_date,
    assign_end_date,
    is_active,
    billable_hours,
    updated_at
FROM ticket_assignments;

CREATE OR REPLACE RULE ticket_manager_scope_insert AS
ON INSERT TO ticket_manager_scope
DO INSTEAD
INSERT INTO ticket_assignments (
    ticket_assignments_id, ticket_id, employee_id, project_id, client_id,
    assigned_by, assigned_date, assign_start_date, assign_end_date, is_active, billable_hours
) VALUES (
    COALESCE(NEW.id, gen_random_uuid()),
    NEW.ticket_id,
    NEW.manager_id,
    NEW.project_id,
    NEW.client_id,
    NEW.assigned_by,
    COALESCE(NEW.assigned_date, CURRENT_DATE),
    NEW.assign_start_date,
    NEW.assign_end_date,
    COALESCE(NEW.is_active, TRUE),
    COALESCE(NEW.billable_hours, 0)
)
RETURNING
    ticket_assignments_id AS id,
    ticket_id,
    employee_id AS manager_id,
    project_id,
    client_id,
    assigned_by,
    assigned_date,
    assign_start_date,
    assign_end_date,
    is_active,
    billable_hours,
    updated_at;

CREATE OR REPLACE RULE ticket_manager_scope_update AS
ON UPDATE TO ticket_manager_scope
DO INSTEAD
UPDATE ticket_assignments
SET ticket_id = NEW.ticket_id,
    employee_id = NEW.manager_id,
    project_id = NEW.project_id,
    client_id = NEW.client_id,
    assigned_by = NEW.assigned_by,
    assigned_date = NEW.assigned_date,
    assign_start_date = NEW.assign_start_date,
    assign_end_date = NEW.assign_end_date,
    is_active = NEW.is_active,
    billable_hours = NEW.billable_hours,
    updated_at = CURRENT_TIMESTAMP
WHERE ticket_assignments_id = OLD.id
RETURNING
    ticket_assignments_id AS id,
    ticket_id,
    employee_id AS manager_id,
    project_id,
    client_id,
    assigned_by,
    assigned_date,
    assign_start_date,
    assign_end_date,
    is_active,
    billable_hours,
    updated_at;

CREATE OR REPLACE RULE ticket_manager_scope_delete AS
ON DELETE TO ticket_manager_scope
DO INSTEAD
DELETE FROM ticket_assignments
WHERE ticket_assignments_id = OLD.id;

-- 7. Ensure ticket_hours_update_history table exists for manager billable-hours change approvals
CREATE TABLE IF NOT EXISTS ticket_hours_update_history (
    ticket_hours_update_history_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES project_master(project_id) ON DELETE CASCADE,
    ticket_id UUID NOT NULL REFERENCES ticket_master(ticket_id) ON DELETE CASCADE,
    old_hours NUMERIC(10,2) NOT NULL DEFAULT 0,
    requested_hours NUMERIC(10,2) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING',
    requested_by UUID NOT NULL REFERENCES employees(employee_id) ON DELETE CASCADE,
    action_by UUID REFERENCES employees(employee_id) ON DELETE SET NULL,
    requested_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    action_at TIMESTAMPTZ,
    remarks TEXT
);

CREATE INDEX IF NOT EXISTS idx_ticket_hours_req_status
    ON ticket_hours_update_history(ticket_id, status);

COMMIT;
