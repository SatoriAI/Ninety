from server.config.settings import Settings
from server.hevy.api import HevyApi, HevyApiClient
from server.hevy.api_stub import HevyApiStub


def hevy_reads_for(settings: Settings) -> HevyApi:
    # The tokens of a local sign-in are made up, and are nothing to send to Hevy.
    return HevyApiStub() if settings.hevy_client_id is None else HevyApiClient()
