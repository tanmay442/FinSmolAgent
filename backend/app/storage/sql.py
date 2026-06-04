"""DDL snippets for persistence, provenance, approvals, and queue tracking."""

DDL = """
-- Existing core tables from architecture remain in place.

-- Tracks pipeline runs and explicit approval gates.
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

-- Provenance for every persisted metric/value used downstream.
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

-- Queue/job tracking for asynchronous Pi and batch tasks.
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
"""
