CREATE INDEX IF NOT EXISTS idx_recovery_strategies_estimated_time
    ON recovery_strategies (estimated_time);
ANALYZE recovery_strategies;
