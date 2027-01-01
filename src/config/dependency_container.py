from functools import lru_cache
from typing import Optional
import os

from azure.ai.projects.aio import AIProjectClient
from azure.identity.aio import DefaultAzureCredential

from src.adapter.providers.realtime_voice.eleven_labs_voice_agent_adapter import (
    ElevenLabsVoiceProviderAdapter,
)
from src.adapter.providers.realtime_voice.foundry_voice_agent_adapter import (
    FoundryVoiceProviderAdapter,
)
from src.adapter.providers.llm.aws_bedrock_provder_adapter import AWSBedrockProviderAdapter
from src.adapter.memory.postgres_stm_adapter import PostgresSTMAdapter
from src.adapter.agent.langchain_agent_adapter import LangChainAgentAdapter
from src.adapter.tools.financial_tools import FINANCIAL_ANALYST_TOOLS

from src.core.ports.llm_provider_port import LLMProviderPort
from src.core.ports.stm_port import STMProviderPort
from src.core.ports.agent_port import AgentPort
from src.core.ports.realtime_voice_provider_port import RealtimeVoiceProviderPort
from src.adapter.providers.realtime_voice.azure_voice_live_provider_adapter import VoiceLiveProviderAdapter


class DependenciesContainer:
    def __init__(self) -> None:
        self.llm_provider: Optional[LLMProviderPort] = None
        self.stm: Optional[STMProviderPort] = None
        self.agent_1: Optional[AgentPort] = None

        self._azure_credential: Optional[DefaultAzureCredential] = None
        self._foundry_project_client: Optional[AIProjectClient] = None
        self._voice_providers: dict[str, RealtimeVoiceProviderPort] = {}

    def get_llm_provider(self) -> LLMProviderPort:
        if self.llm_provider is None:
            self.llm_provider = AWSBedrockProviderAdapter()
        return self.llm_provider

    def get_stm(self) -> STMProviderPort:
        if self.stm is None:
            self.stm = PostgresSTMAdapter()
        return self.stm

    async def get_agent_1(self) -> AgentPort:
        if self.agent_1 is None:
            self.agent_1 = LangChainAgentAdapter(
                agent_name="agent-financial-analyst",
                llm_provider=self.get_llm_provider(),
                system_prompt=(
                    "Eres un agente que ayudas con la evaluación de indicadores clave, "
                    "ratios financieros y tendencias de desempeño. Los analistas realizan "
                    "consultas complejas sobre múltiples periodos financieros y esperan "
                    "obtener resultados rápidos, precisos y con costos controlados para "
                    "apoyar la toma de decisiones de inversión."
                ),
                llm_id="us.anthropic.claude-sonnet-4-5-20250929-v1:0",
                stm_provider=self.get_stm(),
                tools=FINANCIAL_ANALYST_TOOLS,
            )
            await self.agent_1.create_agent()
        return self.agent_1

    def _get_azure_credential(self) -> DefaultAzureCredential:
        if self._azure_credential is None:
            self._azure_credential = DefaultAzureCredential()
        return self._azure_credential

    def _get_foundry_project_client(self) -> AIProjectClient:
        """Instancia una única vez la credencial y el cliente de Azure Foundry."""
        if self._foundry_project_client is None:
            endpoint = os.getenv("FOUNDRY_PROJECT_ENDPOINT") or os.getenv("PROJECT_ENDPOINT")
            if not endpoint:
                raise ValueError("Falta FOUNDRY_PROJECT_ENDPOINT en las variables de entorno.")

            self._foundry_project_client = AIProjectClient(
                endpoint=endpoint,
                credential=self._get_azure_credential(),
            )
        return self._foundry_project_client

    def get_voice_provider(self, provider_type: str = "foundry") -> RealtimeVoiceProviderPort:
        """Resuelve el adaptador correspondiente: 'foundry' o 'elevenlabs'."""
        provider_key = provider_type.lower()

        if provider_key not in self._voice_providers:
            if provider_key == "foundry":
                project_client = self._get_foundry_project_client()
                self._voice_providers["foundry"] = FoundryVoiceProviderAdapter(
                    project_client=project_client
                )

            elif provider_key == "elevenlabs":
                api_key = os.getenv("ELEVENLABS_API_KEY")
                if not api_key:
                    raise ValueError("Falta ELEVENLABS_API_KEY en las variables de entorno.")
                self._voice_providers["elevenlabs"] = ElevenLabsVoiceProviderAdapter(
                    api_key=api_key
                )
            
            elif provider_key == "azure-voicelive":
                endpoint = os.getenv("AZURE_VOICELIVE_ENDPOINT")
                if not endpoint:
                    raise ValueError("Falta AZURE_VOICELIVE_ENDPOINT en las variables de entorno.")
                self._voice_providers["azure-voicelive"] = VoiceLiveProviderAdapter(
                    endpoint=endpoint,
                    credential=self._get_azure_credential(),
                    model=os.getenv("AZURE_VOICELIVE_MODEL", "gpt-realtime"),
                    voice=os.getenv("AZURE_VOICELIVE_VOICE", "en-US-Ava:DragonHDLatestNeural"),
                )

            else:
                raise ValueError(f"Proveedor de voz no soportado: '{provider_type}'")

        return self._voice_providers[provider_key]

    async def close(self) -> None:
        """Libera clientes HTTP/WebSocket compartidos al apagar la aplicación."""
        if self._foundry_project_client is not None:
            await self._foundry_project_client.close()
            self._foundry_project_client = None
        if self._azure_credential is not None:
            await self._azure_credential.close()
            self._azure_credential = None


@lru_cache()
def get_dependencies_container() -> DependenciesContainer:
    return DependenciesContainer()


async def get_agent_1() -> AgentPort:
    return await get_dependencies_container().get_agent_1()


def get_voice_provider_resolver():
    """Retorna la función resolver para inyectarla en los endpoints."""
    return get_dependencies_container().get_voice_provider
