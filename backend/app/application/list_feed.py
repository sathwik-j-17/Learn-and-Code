from collections.abc import Sequence

from app.domain.entities import RankedDiscovery
from app.domain.ports import DiscoveryRepository, Ranker


class ListFeed:
    def __init__(self, discoveries: DiscoveryRepository, ranker: Ranker) -> None:
        self._discoveries = discoveries
        self._ranker = ranker

    async def execute(
        self, limit: int = 20, category: str | None = None
    ) -> Sequence[RankedDiscovery]:
        items = list(await self._discoveries.list_recent(limit=max(limit * 3, 50)))
        if category:
            items = [i for i in items if i.category.lower() == category.lower()]
        ranked = self._ranker.rank(items)
        return ranked[:limit]


class GetDiscovery:
    def __init__(self, discoveries: DiscoveryRepository) -> None:
        self._discoveries = discoveries

    async def execute(self, discovery_id: str) -> RankedDiscovery | None:
        return await self._discoveries.get(discovery_id)
