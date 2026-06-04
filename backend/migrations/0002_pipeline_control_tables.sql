-- 0002_pipeline_control_tables.sql
-- Approval, provenance, and queue/job persistence.

CREATE TABLE IF NOT EXISTS pipeline_runs (
    id UUID PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    current_step VARCHAR(64) NOT NULL,
    run_status VARCHAR(32) NOT NULL,
    approval_state VARCHAR(32) DEFAULT 'NOT_REQUIRED'
);

CREATE TABLE IF NOT EXISTS human_approval_events (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    stage VARCHAR(64) NOT NULL,
    approver_id VARCHAR(128) NOT NULL,
    decision VARCHAR(32) NOT NULL,          -- APPROVED / REJECTED
    rationale TEXT,
    decided_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS metric_provenance (
    id BIGSERIAL PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    pipeline_step VARCHAR(64) NOT NULL,
    metric_key VARCHAR(128) NOT NULL,
    metric_value TEXT NOT NULL,
    unit VARCHAR(32),
    source_system VARCHAR(128) NOT NULL,
    source_document VARCHAR(255) NOT NULL,
    source_location VARCHAR(255) NOT NULL,
    retrieved_at TIMESTAMP NOT NULL,
    confidence REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS execution_jobs (
    id UUID PRIMARY KEY,
    run_id UUID NOT NULL REFERENCES pipeline_runs(id) ON DELETE CASCADE,
    queue_name VARCHAR(64) NOT NULL,
    job_type VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    started_at TIMESTAMP,
    finished_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS execution_job_attempts (
    id BIGSERIAL PRIMARY KEY,
    job_id UUID NOT NULL REFERENCES execution_jobs(id) ON DELETE CASCADE,
    attempt_no INT NOT NULL,
    status VARCHAR(32) NOT NULL,
    stdout_tail TEXT,
    stderr_tail TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_pipeline_runs_status ON pipeline_runs(run_status, approval_state);
CREATE INDEX IF NOT EXISTS idx_metric_provenance_run ON metric_provenance(run_id, pipeline_step);
CREATE INDEX IF NOT EXISTS idx_execution_jobs_status ON execution_jobs(queue_name, status);
