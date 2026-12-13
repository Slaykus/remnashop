from dishka import Provider, Scope, provide

from app.modules.support.bridge import SupportBridge


class SupportProvider(Provider):
    scope = Scope.REQUEST

    support_bridge = provide(SupportBridge)


def get_support_providers() -> list[Provider]:
    return [SupportProvider()]
