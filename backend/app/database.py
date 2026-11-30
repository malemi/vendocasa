from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.db_url import async_database_url

# Every API request looks its session up, and a chat stream holds a connection
# while it runs. `hide_parameters` keeps values, such as account addresses, out
# of database error messages; `pool_pre_ping` survives a database restart.
engine = create_async_engine(
    async_database_url(settings.database_url),
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    hide_parameters=True,
)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        yield session
