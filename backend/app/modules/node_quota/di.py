from dishka import Provider, Scope, provide

from app.modules.node_quota.repository import NodeQuotaRepository


class NodeQuotaProvider(Provider):
    scope = Scope.REQUEST

    node_quota_repository = provide(NodeQuotaRepository)


def get_node_quota_providers() -> list[Provider]:
    return [NodeQuotaProvider()]
