EXPLAIN (ANALYZE, BUFFERS)
SELECT * FROM recovery_strategies
WHERE status = 'published' AND estimated_time BETWEEN 45 AND 46
ORDER BY id LIMIT 10 OFFSET 0;

EXPLAIN (ANALYZE, BUFFERS)
SELECT count(*) FROM recovery_strategies
WHERE status = 'published' AND estimated_time BETWEEN 45 AND 46;
