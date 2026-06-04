-- 0001_core_domain_tables.sql
-- Core domain tables from architecture baseline.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Client Profile and Compliance Table
CREATE TABLE IF NOT EXISTS clients (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entity_name VARCHAR(255) NOT NULL,
    onboarding_status VARCHAR(50) DEFAULT 'PENDING', -- PENDING, VERIFIED, REJECTED
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    kyc_metadata JSONB DEFAULT '{}'
);

-- Parsed Company Fundamentals
CREATE TABLE IF NOT EXISTS company_fundamentals (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(12) NOT NULL,
    fiscal_year INT NOT NULL,
    fiscal_quarter INT,
    metric_key VARCHAR(100) NOT NULL,
    metric_value NUMERIC(18, 4) NOT NULL,
    source_document VARCHAR(255),
    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uniq_metric_period UNIQUE (ticker, fiscal_year, fiscal_quarter, metric_key)
);

-- Processed Time-Series Quantitative Features
CREATE TABLE IF NOT EXISTS quantitative_features (
    id BIGSERIAL PRIMARY KEY,
    ticker VARCHAR(12) NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    rsi_14 REAL,
    macd REAL,
    macd_signal REAL,
    bollinger_upper REAL,
    bollinger_lower REAL,
    rolling_volatility_20 REAL,
    z_score_50 REAL,
    CONSTRAINT uniq_ticker_time UNIQUE (ticker, timestamp)
);

-- Persistent Backtest Result Table
CREATE TABLE IF NOT EXISTS backtest_runs (
    id SERIAL PRIMARY KEY,
    ticker VARCHAR(12) NOT NULL,
    strategy_name VARCHAR(100) NOT NULL,
    backtest_type VARCHAR(50) NOT NULL,
    run_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    sharpe_ratio REAL,
    max_drawdown REAL,
    annualized_return REAL,
    parameters JSONB NOT NULL,
    equity_curve JSONB NOT NULL
);
