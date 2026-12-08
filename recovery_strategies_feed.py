"""Independent anonymous browsing sessions, ordered Redis feed batches."""
from secrets import token_urlsafe
import re

import redis
from fastapi import HTTPException, Request, Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from models import RecoveryStrategy
from recovery_strategies_auth import redis_client

FEED_COOKIE = 'recovery_feed_id'
FEED_TTL = 8 * 60 * 60
FEED_SIZE = 100


def load_feed(db: Session, request: Request, response: Response,
              after_batch: int | None = None) -> tuple[int, list[int]]:
    token = request.cookies.get(FEED_COOKIE, '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}', token):
        token = token_urlsafe(32)
    key = f'recovery:feed:{token}:cards'
    version_key = f'recovery:feed:{token}:batch'
    client = redis_client()
    try:
        with client.lock(f'{key}:lock', timeout=30, blocking_timeout=5):
            previous = [int(value) for value in client.lrange(key, 0, -1)]
            raw_batch = client.get(version_key)
            batch = int(raw_batch) if raw_batch else 0
            # Repeated requests for the same completed batch cannot skip another batch.
            advance = after_batch is not None and after_batch == batch
            if previous:
                live = db.query(RecoveryStrategy.id).filter(
                    RecoveryStrategy.id.in_(previous), RecoveryStrategy.status == 'published'
                ).count()
            else:
                live = 0
            if not previous or not batch or advance or live != len(previous):
                query = db.query(RecoveryStrategy.id).filter(RecoveryStrategy.status == 'published')
                # Prefer a completely new set; for small databases allow repeats between batches.
                fresh = query.filter(~RecoveryStrategy.id.in_(previous)) if previous else query
                ids = [row[0] for row in fresh.order_by(func.random()).limit(FEED_SIZE).all()]
                if len(ids) < FEED_SIZE and previous:
                    remaining = query.filter(RecoveryStrategy.id.in_(previous))
                    ids.extend(row[0] for row in remaining.order_by(func.random()).limit(FEED_SIZE - len(ids)).all())
                previous = ids
                batch += 1
                with client.pipeline(transaction=True) as pipe:
                    pipe.delete(key)
                    if ids:
                        pipe.rpush(key, *ids)
                        pipe.expire(key, FEED_TTL)
                    pipe.setex(version_key, FEED_TTL, str(batch))
                    pipe.execute()
            else:
                with client.pipeline(transaction=True) as pipe:
                    pipe.expire(key, FEED_TTL)
                    pipe.expire(version_key, FEED_TTL)
                    pipe.execute()
    except redis.RedisError as exc:
        raise HTTPException(503, 'Не удалось получить ленту из Redis') from exc
    finally:
        client.close()
    response.set_cookie(FEED_COOKIE, token, max_age=FEED_TTL, httponly=True,
                        secure=request.url.scheme == 'https', samesite='lax', path='/')
    response.headers['Cache-Control'] = 'no-store'
    return batch, previous
