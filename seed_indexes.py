"""Populate the existing PostgreSQL database for the indexes assignment.
Run from backend: python seed_indexes.py
Existing records are not updated or deleted. Re-running does not duplicate seed data.
"""
from sqlalchemy import text
from database import engine

TARGET = 101_000
OWNER = 'indexes_seed_sre_2026'
PREFIX = '[INDEXES] '


def main():
    with engine.begin() as conn:
        # Serialize concurrent invocations of this generator.
        conn.execute(text('SELECT pg_advisory_xact_lock(76081001)'))
        owner = conn.execute(text('''
            INSERT INTO users (username, password_hash)
            VALUES (:username, NULL)
            ON CONFLICT (username) DO NOTHING
            RETURNING id
        '''), {'username': OWNER}).scalar_one_or_none()
        if owner is None:
            row = conn.execute(text('SELECT id, password_hash FROM users WHERE username = :username'),
                               {'username': OWNER}).one()
            if row.password_hash is not None:
                raise RuntimeError('Seed username is already used by a login-enabled account.')
            owner = row.id
        count_query = text('''SELECT count(*) FROM recovery_strategies
                              WHERE creator_id = :owner AND starts_with(title, :prefix)''')
        params = {'owner': owner, 'prefix': PREFIX}
        existing = conn.execute(count_query, params).scalar_one()
        if existing not in (0, TARGET):
            raise RuntimeError(f'Unexpected seed count: {existing}; no changes committed.')
        if not existing:
            media = conn.execute(text('''
                SELECT DISTINCT image_url, video_url
                FROM recovery_strategies
                WHERE status = 'published' AND creator_id <> :owner
                  AND image_url IS NOT NULL AND video_url IS NOT NULL
                ORDER BY image_url, video_url LIMIT 8
            '''), params).all() or [(None, None)]
            insert_sql = text('''
                INSERT INTO recovery_strategies
                    (title, short_description, status, image_url, video_url,
                     estimated_time, cost, created_at, published_at, creator_id)
                SELECT :prefix || (ARRAY[
                    'Резервное копирование БД', 'Восстановление сервера',
                    'Синхронная репликация', 'Асинхронная репликация',
                    'Облачное восстановление', 'Холодное резервирование',
                    'Восстановление файлов', 'Переключение на резервный узел'
                ])[1 + (n % 8)] || ' №' || n,
                'Тестовая стратегия восстановления после сбоя №' || n,
                'published', :image, :video,
                1 + (n * 37 % 1440), 100 + (n * 137 % 9901),
                CURRENT_TIMESTAMP - (n % 365) * INTERVAL '1 day',
                CURRENT_TIMESTAMP - (n % 365) * INTERVAL '1 day', :owner
                FROM generate_series(:first, :last) AS series(n)
            ''')
            chunk = (TARGET + len(media) - 1) // len(media)
            for i, (image, video) in enumerate(media):
                first, last = i * chunk + 1, min((i + 1) * chunk, TARGET)
                if first <= last:
                    conn.execute(insert_sql, {**params, 'first': first, 'last': last,
                                              'image': image, 'video': video})
                    print(f'Prepared {last}/{TARGET} strategies')
            if conn.execute(count_query, params).scalar_one() != TARGET:
                raise RuntimeError('Seed count mismatch; transaction rolled back.')
        total = conn.execute(text('SELECT count(*) FROM recovery_strategies')).scalar_one()
        published = conn.execute(text("SELECT count(*) FROM recovery_strategies WHERE status = 'published'")).scalar_one()
    # Refresh planner statistics after successful commit.
    with engine.begin() as conn:
        conn.execute(text('ANALYZE recovery_strategies'))
    print(f'Seed strategies: {TARGET}')
    print(f'Total strategies: {total}')
    print(f'Published strategies: {published}')
    print('Completed successfully.')


if __name__ == '__main__':
    main()
